import json
from pathlib import Path
import numpy as np

def analyze_turns_audio_time(csv_path):
    rows = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'): continue
            p = [x.strip() for x in line.split(',')]
            if len(p) >= 8 and p[0].lstrip('-').isdigit():
                rows.append({
                    'rf': float(p[1]),
                    'rt': float(p[2]),
                    'db': float(p[3]),
                    'lag': float(p[4]),
                    'conf': float(p[5]),
                    'elev': float(p[6]),
                    'owner': int(p[7])
                })
    if not rows: return []

    # Noise floor from quietest 10%
    all_rms = [max(r['rf'], r['rt']) for r in rows]
    all_rms_sorted = sorted(all_rms)
    floor_n = max(1, len(all_rms_sorted) // 10)
    noise_floor = sum(all_rms_sorted[:floor_n]) / floor_n
    speech_gate = max(0.0035, 2.2 * noise_floor)

    # Label each window (50ms)
    labeled = []
    for w, r in enumerate(rows):
        t_sec = w * 0.050
        is_speech = (r['rf'] >= speech_gate or r['rt'] >= speech_gate)
        labeled.append({
            'w': w,
            't_start': t_sec,
            't_end': t_sec + 0.050,
            'is_speech': is_speech,
            **r
        })

    # Segment into turns (split on >= 300ms silence or clear speaker transition)
    turns = []
    cur_turn = []
    sil_gap = 0
    cur_speaker = None

    for item in labeled:
        if item['is_speech']:
            spk = 'OWNER' if item['owner'] == 1 else 'OTHER'
            if not cur_turn:
                cur_turn.append(item)
                cur_speaker = spk
                sil_gap = 0
            else:
                if spk != cur_speaker and sil_gap >= 3:
                    turns.append((cur_speaker, cur_turn))
                    cur_turn = [item]
                    cur_speaker = spk
                    sil_gap = 0
                else:
                    cur_turn.append(item)
                    sil_gap = 0
        else:
            if cur_turn:
                sil_gap += 1
                if sil_gap >= 6:  # 300ms silence -> close turn
                    turns.append((cur_speaker, cur_turn))
                    cur_turn = []
                    cur_speaker = None
                    sil_gap = 0
    if cur_turn:
        turns.append((cur_speaker, cur_turn))

    turn_list = []
    for idx, (spk_guess, t_frames) in enumerate(turns, 1):
        if len(t_frames) < 2: continue  # skip single 50ms blips
        t_start = t_frames[0]['t_start']
        t_end = t_frames[-1]['t_end']
        dur = round(t_end - t_start, 2)

        lags = np.array([f['lag'] for f in t_frames])
        dbs = np.array([f['db'] for f in t_frames])
        confs = np.array([f['conf'] for f in t_frames])
        owners = [f['owner'] for f in t_frames]

        o_pct = round(sum(owners) / len(owners) * 100.0, 1)
        final_spk = 'OWNER' if o_pct >= 50.0 else 'OTHER'
        color = 'GREEN' if final_spk == 'OWNER' else 'BLUE'

        m_s, s_s = int(t_start // 60), t_start % 60
        m_e, s_e = int(t_end // 60), t_end % 60

        turn_list.append({
            'turn_id': idx,
            'timeframe': f'{m_s:02d}:{s_s:04.1f} - {m_e:02d}:{s_e:04.1f}',
            'start_s': round(t_start, 2),
            'end_s': round(t_end, 2),
            'duration_s': dur,
            'predicted_speaker': final_spk,
            'led_color': color,
            'owner_agreement_pct': o_pct,
            'mean_lag_us': round(float(np.mean(lags)), 1),
            'p50_lag_us': round(float(np.median(lags)), 1),
            'mean_diff_db': round(float(np.mean(dbs)), 1),
            'mean_conf': round(float(np.mean(confs)), 2),
            'active_frames': len(t_frames)
        })
    return turn_list

def main():
    results = {}
    for name in ['REC_0007_2542', 'REC_0008_2548', 'REC_0009_2554', 'REC_0010_2561']:
        csv_file = f'captures/field_20261019/{name}.csv'
        t_list = analyze_turns_audio_time(csv_file)
        results[name] = t_list
        print(f'=== {name} ({len(t_list)} speech turns) ===')
        for t in t_list:
            print(f"  Turn {t['turn_id']:2d} | {t['timeframe']} ({t['duration_s']:4.1f}s) | {t['predicted_speaker']:<5} ({t['led_color']:<5}) | Lag: {t['mean_lag_us']:+5.1f}us (P50: {t['p50_lag_us']:+5.1f}us) | Delta-dB: {t['mean_diff_db']:+4.1f}dB | OwnerAgreement: {t['owner_agreement_pct']:5.1f}%")
        print()

    out_file = Path('captures/field_20261019/prediction_turns.json')
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print(f'Saved prediction turns JSON to {out_file.resolve()}')

if __name__ == '__main__':
    main()
