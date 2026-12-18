"""Entry point.  Local:  python app.py   |  Production:  gunicorn app:app -c gunicorn.conf.py"""
import os

from backend import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")),
            debug=os.getenv("FLASK_ENV") == "development")
