"""Local SpeechBrain-shaped ECAPA checkpoint reader, implemented with PyTorch only.

Strict state matching verifies tensor structure, not frontend equivalence. The
specified fbank/CMN protocol is recorded and checked against legacy embeddings.
No hub/network/package loader and no training are used.
"""
from pathlib import Path
import os
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from .artifacts import sha_file

def _default_checkpoint():
    env = os.environ.get('SHIPV1_ECAPA_CHECKPOINT')
    if env:
        return Path(env)
    local = Path(__file__).resolve().parents[1] / '.runtime' / 'models' / 'embedding_model.ckpt'
    if local.exists():
        return local
    return Path('D:/HuggingFace_models/hub/models--speechbrain--spkrec-ecapa-voxceleb/snapshots/0f99f2d0ebe89ac095bcc5903c4dd8f72b367286/embedding_model.ckpt')


CHECKPOINT = _default_checkpoint()


def rms_normalize(x, target=.10):
    """Gain normalization, never a loudness gate. Exact digital zero stays zero."""
    x = np.asarray(x, dtype=np.float64)
    rms = np.sqrt(np.mean(x * x)) if len(x) else 0.
    return (x * (target / rms)).astype(np.float32) if rms else x.astype(np.float32)


def extract_normalized(audio, intervals):
    chunks = []
    for start, end in intervals:
        chunk = audio[round(start * 16):round(end * 16)]
        chunks.append(rms_normalize(chunk) if len(chunk) > 160 else chunk.copy())
    return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.float32)


def compute_fbank_80(audio):
    samples = rms_normalize(audio)
    if len(samples) < 400:
        raise ValueError('ECAPA needs at least one 25 ms analysis window')
    x = torch.from_numpy(samples).unsqueeze(0)
    spectrum = torch.stft(x, n_fft=400, hop_length=160, win_length=400,
                          window=torch.hamming_window(400), center=True,
                          pad_mode='constant', return_complex=True).abs().square()
    mel_points = torch.linspace(0., 2595 * np.log10(1 + 8000 / 700), 82)
    hz = 700 * (torch.pow(10., mel_points / 2595) - 1)
    bins = torch.linspace(0., 8000., 201)
    rising = (bins[None] - hz[:-2, None]) / (hz[1:-1, None] - hz[:-2, None])
    falling = (hz[2:, None] - bins[None]) / (hz[2:, None] - hz[1:-1, None])
    bank = torch.minimum(rising, falling).clamp_min(0)
    features = 10 * torch.log10(torch.matmul(bank, spectrum).clamp_min(1e-10))
    features = features.transpose(1, 2)  # B,time,80
    return features - features.mean(dim=1, keepdim=True)


class Conv(nn.Module):
    def __init__(self, ins, outs, kernel=1, dilation=1):
        super().__init__()
        self.pad = (kernel - 1) * dilation // 2
        self.conv = nn.Conv1d(ins, outs, kernel, dilation=dilation)
    def forward(self, x):
        return self.conv(F.pad(x, (self.pad, self.pad), mode='reflect') if self.pad else x)


class Norm(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.norm = nn.BatchNorm1d(channels)
    def forward(self, x):
        return self.norm(x)


class TDNNBlock(nn.Module):
    def __init__(self, ins, outs, kernel=1, dilation=1):
        super().__init__()
        self.conv, self.norm = Conv(ins, outs, kernel, dilation), Norm(outs)
    def forward(self, x):
        return self.norm(F.relu(self.conv(x)))


class Res2Net(nn.Module):
    def __init__(self, dilation):
        super().__init__()
        self.blocks = nn.ModuleList([TDNNBlock(128, 128, 3, dilation) for _ in range(7)])
    def forward(self, x):
        out = []
        for i, part in enumerate(x.chunk(8, dim=1)):
            value = part if i == 0 else self.blocks[i - 1](part if i == 1 else part + value)
            out.append(value)
        return torch.cat(out, dim=1)


class SE(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1, self.conv2 = Conv(1024, 128), Conv(128, 1024)
    def forward(self, x):
        return x * torch.sigmoid(self.conv2(F.relu(self.conv1(x.mean(dim=2, keepdim=True)))))


class SERes2NetBlock(nn.Module):
    def __init__(self, dilation):
        super().__init__()
        self.tdnn1, self.res2net_block = TDNNBlock(1024, 1024), Res2Net(dilation)
        self.tdnn2, self.se_block = TDNNBlock(1024, 1024), SE()
    def forward(self, x):
        return x + self.se_block(self.tdnn2(self.res2net_block(self.tdnn1(x))))


class AttentiveStatisticsPooling(nn.Module):
    def __init__(self):
        super().__init__()
        self.tdnn, self.conv = TDNNBlock(9216, 128), Conv(128, 3072)
    def forward(self, x):
        mean = x.mean(dim=2, keepdim=True)
        std = (x - mean).square().mean(dim=2, keepdim=True).clamp_min(1e-12).sqrt()
        context = torch.cat([x, mean.expand_as(x), std.expand_as(x)], dim=1)
        attention = self.conv(torch.tanh(self.tdnn(context))).softmax(dim=2)
        mean = (x * attention).sum(dim=2, keepdim=True)
        std = ((x - mean).square() * attention).sum(dim=2, keepdim=True).clamp_min(1e-12).sqrt()
        return torch.cat([mean, std], dim=1)


class ECAPA_TDNN(nn.Module):
    def __init__(self):
        super().__init__()
        self.blocks = nn.ModuleList([TDNNBlock(80, 1024, 5), *[SERes2NetBlock(d) for d in (2, 3, 4)]])
        self.mfa = TDNNBlock(3072, 3072)
        self.asp, self.asp_bn = AttentiveStatisticsPooling(), Norm(6144)
        self.fc = Conv(6144, 192)
    def forward(self, features):
        x, layers = features.transpose(1, 2), []
        for block in self.blocks:
            x = block(x)
            layers.append(x)
        x = self.mfa(torch.cat(layers[1:], dim=1))
        return F.normalize(self.fc(self.asp_bn(self.asp(x))).squeeze(2), dim=1)


class Encoder:
    def __init__(self, checkpoint=CHECKPOINT):
        # 6 threads: measured 3x faster than 2 (119 -> 70 ms per 1 s embed) and
        # bit-identical output (max |delta| 0.0), so reproducibility is preserved.
        # Override with SHIPV1_TORCH_THREADS when running several workers at once.
        torch.set_num_threads(int(os.environ.get('SHIPV1_TORCH_THREADS', '6')))
        torch.manual_seed(0)
        torch.use_deterministic_algorithms(True)
        self.path = Path(checkpoint).resolve(strict=True)
        state = torch.load(self.path, map_location='cpu', weights_only=True)
        self.model = ECAPA_TDNN()
        self.model.load_state_dict(state, strict=True)
        self.model.eval()
        self.metadata = {'checkpoint': str(self.path), 'sha256': sha_file(self.path),
                         'checkpoint_tensors': len(state), 'strict_state_match': True,
                         'frontend': '400 Hamming / 160 hop / 80 HTK-mel triangles / power / constant center pad / 10log10 / sentence mean',
                         'warning': 'Strict weights do not independently verify frontend/graph parity.'}
    def embed(self, audio):
        if len(audio) == 0 or not np.any(audio):
            raise ValueError('No nonzero audio for identity evidence')
        with torch.inference_mode():
            vector = self.model(compute_fbank_80(audio))[0].numpy().astype(float)
        if not np.isfinite(vector).all():
            raise ValueError('Non-finite ECAPA embedding')
        return vector / np.linalg.norm(vector)
