# jcode environment is sourced for interactive SSH login shells.
export PATH="$HOME/.local/bin:$PATH"
if [ -r /etc/jcode/env ]; then
  set -a
  . /etc/jcode/env
  set +a
fi
