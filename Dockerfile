FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home ips
COPY layout.py i18n.py release_info.py app.py wsgi.py management.py runtime.py ./
COPY protocol ./protocol
COPY templates ./templates
COPY raspberry-pi ./raspberry-pi
RUN python -c "from release_info import VERSION; open('raspberry-pi/VERSION','w').write(VERSION+'\n')"
USER ips
EXPOSE 8000
CMD ["gunicorn", "--preload", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-", "wsgi:app"]
