#!/usr/bin/env bash
# One-time local setup on macOS.  Usage: bash setup_mac.sh
set -e
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
echo "Done. Next: edit .env, create the database (see README), copy your model files into models/, then: python app.py"
