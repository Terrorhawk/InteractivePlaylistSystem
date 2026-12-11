"""Announcement management and immutable, event-scoped image delivery."""
import hashlib
import json
import re
import time
import uuid
from flask import abort, g, jsonify, redirect, render_template, request, Response, session
from narrowcasting import message_window, settings_for, image_type, image_url, MAX_IMAGE
from offline_format import offline_html


def install_narrowcasting(app, query, execute, allowed):
    def event_access(slug, manage=True):
        if not g.site: abort(404)
        event=query('SELECT * FROM events WHERE site_id=? AND slug=?',(g.site['id'],slug),one=True)
        if not event: abort(404)
        if manage and (not g.user or not allowed(event=event)): abort(403)
        return event

    @app.get('/<slug>/message-image/<identifier>')
    def message_image(slug,identifier):
        event=event_access(slug,False)
        row=query('SELECT content,mime FROM message_images WHERE event_id=? AND id=?',(event['id'],identifier),one=True)
        if not row: abort(404)
        response=Response(bytes(row['content']),mimetype=row['mime'])
        response.set_etag(identifier)
        return response.make_conditional(request)

    @app.post('/<slug>/messages/preview')
    def announcement_preview(slug):
        event_access(slug)
        value=request.get_json(silent=True) or {}
        if not isinstance(value,dict):abort(400)
        body=value.get('body','')
        if not isinstance(body,str) or len(body)>2000: abort(400)
        return jsonify(html=str(offline_html(body)))

    @app.route('/<slug>/messages',methods=['GET','POST'])
    def announcement_settings(slug):
        event=event_access(slug)
        settings=json.loads(event['settings']); config=settings_for(settings)
        if request.method=='GET':return render_template('messages.html',event=event,announcements=config,message_timezone=settings.get('layout',{}).get('new_year',{}).get('timezone','Europe/Amsterdam'),csrf=session['csrf'])
        action=request.form.get('action')
        try:
            if action=='schedule':
                try:
                    interval=int(request.form.get('interval','10'))*60
                    duration=int(request.form.get('duration','60'))
                except ValueError:raise ValueError('Kies een geldige interval en een kortere weergaveduur.') from None
                if not 60<=interval<=86400 or not 5<=duration<=600 or duration>=interval: raise ValueError('Kies een geldige interval en een kortere weergaveduur.')
                enabled=request.form.get('enabled')=='yes'
                if enabled!=config['enabled'] or interval!=config['interval']:config['anchor']=int(app.config.get('CLOCK',time.time)()*1000)
                config.update(enabled=enabled,interval=interval,duration=duration,live=request.form.get('live')=='yes',offline=request.form.get('offline')=='yes')
            elif action=='save_message':
                identifier=request.form.get('id') or str(uuid.uuid4())
                previous=next((m for m in config['messages'] if m['id']==identifier),None)
                if request.form.get('id') and previous is None:abort(404)
                if previous is None and len(config['messages'])>=20:raise ValueError('Maximaal 20 berichten per event.')
                title=request.form.get('title','').strip();body=request.form.get('body','').strip()
                if len(title)>120 or len(body)>2000:raise ValueError('Titel maximaal 120 tekens; bericht maximaal 2000 tekens.')
                message=dict(id=identifier,title=title,body=body,enabled=request.form.get('enabled')=='yes')
                message.update(message_window(request.form,previous or {},settings.get('layout',{}).get('new_year',{}).get('timezone','Europe/Amsterdam')))
                for key,default in [('background','#101418'),('text','#f5f7f8'),('accent','#b7f36b')]:
                    value=request.form.get(key,default)
                    if not re.fullmatch(r'#[0-9a-fA-F]{6}',value):raise ValueError('Ongeldige kleur.')
                    message[key]=value
                current_image=previous.get('image','') if previous else ''
                link=request.form.get('image_url','').strip()
                message['image']=image_url(link) if link else current_image
                if request.form.get('remove_image')=='yes':message['image']=''
                upload=request.files.get('image_file')
                if upload and upload.filename:
                    data=upload.read(MAX_IMAGE+1);upload.close();mime=image_type(data);digest=hashlib.sha256(data).hexdigest()
                    if not query('SELECT id FROM message_images WHERE event_id=? AND id=?',(event['id'],digest),one=True):
                        execute(g.db,'INSERT INTO message_images (event_id,id,mime,content) VALUES (?,?,?,?)',(event['id'],digest,mime,data))
                    message['image']='/'+slug+'/message-image/'+digest
                if not title and not body and not message['image']:raise ValueError('Vul tekst in of kies een afbeelding.')
                config['messages']=[message if m['id']==identifier else m for m in config['messages']] if previous else config['messages']+[message]
            elif action in ('delete_message','test_message'):
                identifier=request.form.get('id')
                if not any(m['id']==identifier for m in config['messages']):abort(404)
                if action=='delete_message':
                    config['messages']=[m for m in config['messages'] if m['id']!=identifier]
                    if config.get('test',{} ) and config['test']['id']==identifier:config['test']=None
                else:
                    stamp=int(app.config.get('CLOCK',time.time)()*1000);config['test']=dict(id=identifier,start=stamp,end=stamp+30000)
            elif action=='test_stop':config['test']=None
            else:abort(400)
        except (ValueError,TypeError) as error:abort(400,str(error))
        settings['narrowcast']=config
        cursor=execute(g.db,'UPDATE events SET settings=?,revision=revision+1 WHERE id=? AND revision=?',(json.dumps(settings),event['id'],request.form.get('revision','')))
        if cursor.rowcount!=1:abort(409,'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
        used={m['image'].rsplit('/',1)[-1] for m in config['messages'] if m.get('image','').startswith('/'+slug+'/message-image/')}
        for row in query('SELECT id FROM message_images WHERE event_id=?',(event['id'],)):
            if row['id'] not in used:execute(g.db,'DELETE FROM message_images WHERE event_id=? AND id=?',(event['id'],row['id']))
        g.db.commit()
        if request.accept_mimetypes.best=='application/json':return jsonify(ok=True)
        return redirect(request.path)
