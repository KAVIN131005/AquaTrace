"""Cross-platform first launch. Use an isolated environment inside this folder."""
import os
import subprocess
import sys
from pathlib import Path
import venv

def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    env = root/'.venv'
    exe = env/('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not exe.exists():
        print('Creating the local Python environment...', flush=True)
        venv.create(env, with_pip=True)
    requirements = root/'requirements-api.txt'
    installed = env/'installed-requirements.txt'
    if not installed.exists() or installed.read_bytes() != requirements.read_bytes():
        print('Installing project dependencies. The first run requires internet.', flush=True)
        subprocess.run([str(exe), '-m', 'pip', 'install', '-r', str(requirements)],check=True)
        installed.write_bytes(requirements.read_bytes())
    subprocess.run([str(exe), 'test_full_project.py' if '--test' in sys.argv else 'launch_local.py'],check=True)

if __name__ == '__main__':
    main()
