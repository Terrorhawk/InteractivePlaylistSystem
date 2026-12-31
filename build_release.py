"""Build the alpha ZIP from an explicit allowlist; never include local secrets."""
import ast
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
from release_info import VERSION
FILES = [
    # Application and event runtime.
    'app.py', 'wsgi.py', 'configuration.py', 'database.py', 'auth.py',
    'presentation.py', 'request_context.py', 'admin_routes.py', 'event_routes.py',
    'layout_routes.py', 'monitor_routes.py', 'management.py', 'layout.py',
    'runtime.py', 'runtime_storage.py', 'runtime_storage_v4.py', 'runtime_records.py', 'runtime_store_v5.py', 'device_records.py', 'event_rule_records.py', 'event_store.py', 'playback.py', 'visitor_routes.py',
    'narrowcasting.py', 'narrowcast_routes.py', 'offline_format.py', 'event_monitor.py', 'media.py', 'catalogue_service.py', 'i18n.py', 'release_info.py',
    'protocol/ips_remote.py', 'protocol/player_v6.py', 'protocol/player_state.py',
    # Templates and rendered script/style includes.
    'templates/database_unavailable.html', 'templates/login.html', 'templates/page.html', 'templates/music.html',
    'templates/management_icons.html', 'templates/management_panel.html', 'templates/player_controls.html', 'templates/music_admin.css',
    'templates/messages.html', 'templates/messages_script.js', 'templates/announcement.html', 'templates/announcement_script.js',
    'templates/monitor.html', 'templates/screens.html', 'templates/new_year.html',
    'templates/layout.html', 'templates/theme.html', 'templates/footer.html',
    'templates/monitor_waveforms.html', 'templates/base_style.css', 'templates/music_script.js',
    'templates/monitor_script.js', 'templates/screens_script.js',
    'templates/screen_install_help.html', 'templates/screen_install_help.js',
    'templates/fireworks_engine.js', 'templates/celebration_script.js', 'templates/monitor_clock.js',
    # Deployment, documentation and reproducible checks.
    'requirements.txt', 'Dockerfile', '.dockerignore', '.gitignore',
    '.env.example', '.env.external-db.example',
    'compose.yaml', 'compose.external-db.yaml',
    'compose.registry.yaml', 'compose.registry.external-db.yaml', 'DOCKER.md', 'STORAGE-MIGRATION.md',
    'portainer-stack.yaml', 'portainer-external-db.yaml',
    'CHANGELOG.md', 'RELEASE-NOTES-0.2.21-alpha4.md', 'RELEASE-NOTES-0.2.21-alpha5.md', 'RELEASE-NOTES-0.2.21-alpha6.md', 'RELEASE-NOTES-0.2.21-alpha7.md', 'RELEASE-NOTES-0.2.21-alpha8.md', 'RELEASE-NOTES-0.2.21-alpha9.md', 'RELEASE-NOTES-0.2.21-alpha10.md', 'README.md', 'REFACTORING.md', 'VALIDATIE.md', 'NOTICE.md', 'build_release.py',
    'tests/test_runtime_loading.py', 'tests/test_runtime_storage.py', 'tests/test_database_outage.py', 'tests/test_app.py', 'tests/test_runtime.py', 'tests/test_pi_jobs.py', 'tests/test_pi_overlay.py', 'tests/test_pi_profiles.py', 'tests/test_pi_register.py', 'tests/test_pi_state.py', 'tests/test_pi_display.py',
    'tests/test_narrowcasting.py', 'tests/test_offline_format.py', 'tests/test_recovery.py', 'tests/test_pi_agent.py', 'tests/test_distribution.py',
    'tests/test_fireworks.py', 'tests/test_frontend.py', 'tests/test_mariadb.py',
    # Pi installation payload. VERSION is generated from release_info below.
    'raspberry-pi/README.md', 'raspberry-pi/install.sh',
    'raspberry-pi/prepare-master-image.sh', 'raspberry-pi/update.sh',
    'raspberry-pi/jobs.py', 'raspberry-pi/agent.py', 'raspberry-pi/launcher.py',
    'raspberry-pi/overlay_update.py', 'raspberry-pi/restore_state.py', 'raspberry-pi/register.py', 'raspberry-pi/ips-help', 'raspberry-pi/display-mode.sh',
    'raspberry-pi/setup.html', 'raspberry-pi/VERSION',
    'raspberry-pi/ips-display.plymouth', 'raspberry-pi/ips-display.script',
    'raspberry-pi/ips-plymouth-1280x720.png', 'raspberry-pi/ips-plymouth-cover.png',
    'raspberry-pi/ips-plymouth-track.png', 'raspberry-pi/ips-plymouth-fill.png',
]

def build_release(output=None):
    output = Path(output) if output is not None else ROOT.parent / ('IPS-multisite-'+VERSION+'.zip')
    if len(FILES) != len(set(FILES)):
        raise ValueError('Duplicate release path')
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            path = ROOT / name
            if path.suffix == '.py':
                ast.parse(path.read_text(encoding='utf-8'), feature_version=(3, 12))
            if name == 'raspberry-pi/VERSION':
                archive.writestr(name, VERSION + '\n')
            else:
                archive.write(path, name)
    return output


if __name__ == '__main__':
    print(build_release())
