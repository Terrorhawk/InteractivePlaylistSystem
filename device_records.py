"""Typed monitor metadata/jobs with a compatibility boundary for existing handlers."""
import json
import re
from runtime_records import Record

SPECS={
 'metadata':Record([(k,'TEXT') for k in ('hostname','model','serial','mac','ip','network','interface','os','os_version','monitor_version','arch','ram','updates','wifi_profiles_revision')]),
 'pending_command':Record([('id','TEXT'),('type','TEXT'),('value','TEXT')]),
 'action_status':Record([(k,'TEXT') for k in ('id','type','state','updated_at','message','target_version','previous_version')]),
}
PREFIX={'metadata':'device_info_','pending_command':'device_pending_','action_status':'device_action_'}


def packed(name,value):return {PREFIX[name]+k:v for k,v in SPECS[name].encode(value).items()}


def hydrate(row):
    if row is None:return None
    result=dict(row)
    if not result.get('device_storage_version'):return result
    for name,spec in SPECS.items():
        value=spec.decode({k:result[PREFIX[name]+k] for k in spec.columns})
        result[name]=json.dumps(value,ensure_ascii=False) if value is not None else None
    return result


def migrate(app,db,connection):
    columns={r[0] for r in db.execute(connection,'SELECT * FROM monitor_devices LIMIT 0').description}
    declarations={'device_storage_version':'INTEGER NOT NULL DEFAULT 0'}
    for name,spec in SPECS.items():
        # All values are initially nullable so interrupted DDL can be resumed.
        for declaration in spec.definition.split(', '):
            key,typ=declaration.split(' ',1)
            declarations[PREFIX[name]+key]=typ.replace(' NOT NULL','')
    for name,definition in declarations.items():
        if name not in columns:db.execute(connection,f'ALTER TABLE monitor_devices ADD COLUMN {name} {definition}')
    rows=db.execute(connection,'SELECT id,metadata,pending_command,action_status FROM monitor_devices WHERE device_storage_version=0').fetchall()
    for row in rows:
        values={}
        for name in SPECS:values.update(packed(name,json.loads(row[name]) if row[name] else {} if name=='metadata' else None))
        db.execute(connection,'UPDATE monitor_devices SET '+','.join(c+'=?' for c in values)+",metadata='',pending_command=NULL,action_status=NULL,device_storage_version=5 WHERE id=?",(*values.values(),row['id']))
    connection.commit()


def adapters(query,execute):
    def read(sql,args=(),one=False):
        result=query(sql,args,one=one)
        if 'monitor_devices' not in sql or not ('*' in sql):return result
        return hydrate(result) if one else [hydrate(r) for r in result]
    def write(connection,sql,args=()):
        if not any(n in sql for n in SPECS) or 'monitor_devices' not in sql:return execute(connection,sql,args)
        insert=re.fullmatch(r'INSERT INTO monitor_devices\(([^)]+)\) VALUES \(([^)]+)\)',sql)
        if insert:
            names=insert[1].split(',');tokens=insert[2].split(',');data={};iterator=iter(args)
            for name,token in zip(names,tokens,strict=True):
                value=next(iterator) if token=='?' else None
                if name in SPECS:
                    data.update(packed(name,json.loads(value) if value else {} if name=='metadata' else None))
                    data[name]='' if name=='metadata' else None
                else:data[name]=value
            for name in SPECS:
                if name not in data:
                    data.update(packed(name,{} if name=='metadata' else None))
                    data[name]='' if name=='metadata' else None
            data['device_storage_version']=5
            return execute(connection,'INSERT INTO monitor_devices ('+','.join(data)+') VALUES ('+','.join('?' for _ in data)+')',tuple(data.values()))
        update=re.fullmatch(r'UPDATE monitor_devices SET (.+) WHERE (.+)',sql)
        if not update:return execute(connection,sql,args)
        assignments=[];parameters=[];iterator=iter(args)
        for assignment in update[1].split(','):
            name,placeholder=assignment.split('=',1)
            if placeholder!='?':raise ValueError('Unsupported device update expression')
            value=next(iterator)
            if name in SPECS:
                values=packed(name,json.loads(value) if value else {} if name=='metadata' else None)
                assignments.extend(c+'=?' for c in values);parameters.extend(values.values())
                assignments.append(name+'=?');parameters.append('' if name=='metadata' else None)
            else:assignments.append(assignment);parameters.append(value)
        assignments.append('device_storage_version=5')
        terms=update[2].split(' AND ');conditions=[]
        for term in terms:
            if term=='pending_command IS NULL':conditions.append('device_pending_kind=0');continue
            if term.endswith('=?'):
                name=term[:-2];value=next(iterator)
                if name in SPECS:
                    values=packed(name,json.loads(value) if value else None)
                    for col,val in values.items():
                        conditions.append(f'({col}=? OR ({col} IS NULL AND ? IS NULL))');parameters.extend((val,val))
                else:conditions.append(term);parameters.append(value)
            else:conditions.append(term)
        return execute(connection,'UPDATE monitor_devices SET '+','.join(assignments)+' WHERE '+' AND '.join(conditions),tuple(parameters))
    return read,write
