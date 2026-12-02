# NammaNex — Bengaluru Civic Services

A citizen-first civic reporting prototype with a clean Bengaluru-inspired interface.

## Run locally
Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000.

## Features
- Responsive Home, Dashboard, Report Issue and Track pages
- English, Kannada and Hindi interface selector
- Citizen registration and login
- Complaint submission with exact area/landmark stored per ticket
- Category-based department suggestions and similar-report detection
- Ticket tracking and status history
- Subtle page transitions and accessible reduced-motion handling
- No AI-generated images, decorative AI art, gold/yellow palette, sample button or footer

## Bengaluru photograph
The homepage uses a real photograph of Vidhana Soudha from Wikimedia Commons:
- Photograph: Bharatahs, “Vidhana Soudha in Bengaluru.jpg”
- Source: https://commons.wikimedia.org/wiki/File:Vidhana_Soudha_in_Bengaluru.jpg
- License: CC BY-SA 4.0 (attribution and share-alike); the image is linked from Wikimedia's upload server in the HTML.
- If offline or blocked by network policy, the image may not load; the rest of the site remains usable.

## Notes
This is a demo prototype, not an official BBMP service. Department routing is a suggestion and reports are stored in a local SQLite database. The interface language selector translates the visible page interface; complaint text remains user-entered. For production, configure a secure secret, restrict CORS, use HTTPS, and integrate approved civic workflows.
