# Healthy Bites (Flask)
Local: `pip install -r requirements.txt` → `python app.py` → http://127.0.0.1:5000 . Admin: /admin/login (locally Kana24 / 1234 is created automatically).
If you used the previous zip, nothing to migrate: the new image column is added automatically.
Render: build `pip install -r requirements.txt`, start `gunicorn app:app`. Add a PostgreSQL database and set DATABASE_URL, SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD (use a strong password). Uploaded images are lost on redeploy unless you add a Render persistent disk mounted at static/uploads.
Google: verify domain in Search Console, submit /sitemap.xml, request indexing, then create a Google Business Profile with the same address and phone. Rankings are not guaranteed.
