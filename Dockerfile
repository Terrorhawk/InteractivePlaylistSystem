FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home ips
COPY app.py wsgi.py configuration.py database.py auth.py \
    presentation.py request_context.py admin_routes.py event_routes.py \
    layout_routes.py monitor_routes.py management.py layout.py \
    runtime.py runtime_storage.py runtime_storage_v4.py runtime_records.py runtime_store_v5.py device_records.py event_rule_records.py event_store.py playback.py visitor_routes.py \
    narrowcasting.py narrowcast_routes.py offline_format.py event_monitor.py media.py catalogue_service.py i18n.py release_info.py ./
COPY protocol ./protocol
COPY templates ./templates
COPY raspberry-pi ./raspberry-pi
RUN python -c "from release_info import VERSION; open('raspberry-pi/VERSION','w').write(VERSION+'\n')"
USER ips
EXPOSE 8000
CMD ["gunicorn", "--preload", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-", "wsgi:app"]
