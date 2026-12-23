# Design Workspace — Instructions (Agent-Scoped)

> This folder is specialized for this task (body + PCB + circuits design) and must not disturb the flow of anything outside the folder and the main flow should remain unchanged.

This file is a reminder for any AI agent or human reading this folder.

## 1. Scope of this folder

- This agent works ONLY on: body / mechanical form, PCB, circuits, schematics, wiring diagrams, BOM, enclosure, power chain for Brain2 v2.
- Work location is ONLY: `Design/` inside this repo.
- Allowed deliverables here: `.md` notes, diagrams (mermaid), schematics, pin maps, BOM tables, layout notes, DFM checks.

## 2. Isolation rules (mandatory)

1. **Work ONLY inside `Design/`.** Do not create, edit, or delete any file outside `Design/`.
2. **Read is allowed repo-wide.** You may READ `brain2v2.md`, `TRACKER.md`, `phase0a_test.md`, `firmware/`, `tools/`, `captures/` for context, but NEVER edit/change anything outside `Design/`.
3. **Never update the root `TRACKER.md`.** Another agent is already working on the main flow. The main flow should remain unchanged by this design task.
4. **Never touch workflow files:** `basic_instructions.md`, root `TRACKER.md`, `MANUAL.md` (if created), `requirements.txt`, `.env`, firmware sketches, tools, uploads.
5. **Own tracker only:** update `Design/TRACKER_DESIGN.md`, never the root tracker.
6. **One concern per edit**, small reviewable changes, inside `Design/` only.
7. **Diagrams:** any mermaid block in `Design/` must be validated with the `mermaid-diagrams` skill checker before finishing (0 failed).

## 3. How to start a session in this folder

1. Read `Design/INSTRUCTIONS.md` (this file).
2. Read `Design/TRACKER_DESIGN.md` (design status).
3. Read repo context as needed (spec + root tracker, read-only).
4. State the design subtask in one paragraph.
5. Do the work, write outputs only to `Design/`.
6. End with: what changed (inside `Design/`), what was measured/verified, what is next, what is blocked.

## 4. Current design context (read-only snapshot, 2026-10-02)

- Two-piece system (locked 2026-09-26): (1) pendant hub (ESP32-S3, INMP441 air-mic, SD, battery, button, LED), (2) mastoid clip (contact sensor + tag, wired MVP).
- Pendant recorder pins (from root tracker): SD SPI 12/13/11/10, INMP441 SD16/WS17/SCK18, MPU SDA5/SCL6 (when used), piezo test GPIO4.
- Power: side 5V pin is INPUT-ONLY (0.5V with USB in), module powered from OUT pad (4.7V on USB) → 4MHz SD mount OK. Bench on 3V3; boost stage (TP4056 + MT3608) still planned for battery.
- No in-ear, ever (user constraint). Mastoid surface-clip only.
- This snapshot may go stale — re-read root docs (read-only) when needed, do not copy them here wholesale.
