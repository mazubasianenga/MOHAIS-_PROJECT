"""Starts the web server on your own computer. Run with:  python run.py"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    # 127.0.0.1 means "only this computer can connect". debug=False is safer.
    app.run(host="127.0.0.1", port=5000, debug=False)
