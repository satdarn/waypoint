"""WSGI entry point.

Production:   gunicorn wsgi:app
Development:  python wsgi.py   (Flask's development server; never use in production)
"""

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=app.config["HOST"], port=app.config["PORT"])
