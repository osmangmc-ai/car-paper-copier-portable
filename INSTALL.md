# INSTALL

## Fast install on another Mac with OpenClaw already installed

1. Copy this whole folder to the target Mac, for example:
   - `~/car-paper-copier-portable/`

2. Create folders if missing:
```bash
mkdir -p ~/car-paper-copier-portable/logs
mkdir -p ~/car-paper-copier-portable/state
```

3. If the target Mac uses a Python virtualenv, create one (optional but recommended):
```bash
cd ~/car-paper-copier-portable
python3 -m venv .venv
source .venv/bin/activate
```

4. This copier is currently stdlib-only, so no pip install step should be needed unless the code changes later.

5. Update the LaunchAgent plist path token:
```bash
sed -i '' "s#__INSTALL_DIR__#$HOME/car-paper-copier-portable#g" ~/car-paper-copier-portable/com.mroz.polymarket.copier-car.plist
```

6. Copy plist into LaunchAgents:
```bash
cp ~/car-paper-copier-portable/com.mroz.polymarket.copier-car.plist ~/Library/LaunchAgents/com.mroz.polymarket.copier-car.plist
```

7. Load/start it:
```bash
launchctl bootout gui/$(id -u)/com.mroz.polymarket.copier-car 2>/dev/null || true
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.mroz.polymarket.copier-car.plist
launchctl enable gui/$(id -u)/com.mroz.polymarket.copier-car
launchctl kickstart -k gui/$(id -u)/com.mroz.polymarket.copier-car
```

8. Verify:
```bash
launchctl print gui/$(id -u)/com.mroz.polymarket.copier-car
ls -la ~/car-paper-copier-portable/logs ~/car-paper-copier-portable/state
```

## Manual one-shot run
```bash
cd ~/car-paper-copier-portable
python3 copier.py
```

## What the receiving agent should know
- This is a **paper-only** copier.
- It uses the exact current local CAR config from Quora's machine.
- Expected outputs:
  - `logs/paper_fills.jsonl`
  - `state/state.json`
- If the receiving agent wants to install to a different directory, just replace `__INSTALL_DIR__` in the plist with the chosen path.
