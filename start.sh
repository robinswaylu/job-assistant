#!/bin/bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ ! -d "venv" ]; then
  echo "🔧 Setting up virtual environment for the first time..."
  python3 -m venv venv
  source venv/bin/activate
  echo "📦 Installing dependencies..."
  pip install flask flask-cors pdfplumber python-docx python-jobspy anthropic openai --quiet
  echo "✅ Setup complete!"
else
  source venv/bin/activate
fi

echo ""
echo "🚀 Starting Job Application Assistant..."
echo "👉 Open your browser and go to: http://localhost:5050"
echo "   Press Ctrl+C to stop the server."
echo ""
python app.py
