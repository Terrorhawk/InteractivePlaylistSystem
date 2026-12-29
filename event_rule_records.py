"""Fixed event rules are ordinary columns; flexible appearance data stays separate."""
import json
from configuration import RULES

FIELDS=[*RULES,'offline_text']
RULE_COLUMNS = ('rule_presence', *('rule_' + field for field in FIELDS))


def load_settings(row):
    settings = json.loads(row['settings']) if 'settings' in row.keys() else {}
    for index, field in enumerate(FIELDS):
        if row['rule_presence'] & (1 << index):
            settings[field] = row['rule_' + field]
    return settings


def split(value):
    settings=json.loads(value);extra={k:v for k,v in settings.items() if k not in FIELDS}
    mask=sum(1<<i for i,k in enumerate(FIELDS) if k in settings)
    columns={('rule_'+k):settings.get(k) for k in FIELDS}
    return json.dumps(extra,ensure_ascii=False),columns|dict(rule_presence=mask,rule_storage_version=5)


def hydrate(row):
    if row is None:return None
    result=dict(row)
    if 'settings' not in result or result.get('rule_storage_version')!=5:return result
    result['settings']=json.dumps(load_settings(result),ensure_ascii=False)
    return result


def rewrite(sql,args):
    if not sql.startswith('UPDATE events SET ') or 'settings=?' not in sql:return sql,args
    before,where=sql.split(' WHERE ',1);assignments=before[len('UPDATE events SET '):].split(',');values=iter(args);out=[];params=[]
    for assignment in assignments:
        if assignment=='settings=?':
            settings,rules=split(next(values));out.append('settings=?');params.append(settings)
            out.extend(k+'=?' for k in rules);params.extend(rules.values())
        else:
            out.append(assignment)
            for _ in range(assignment.count('?')):params.append(next(values))
    params.extend(values)
    return 'UPDATE events SET '+','.join(out)+' WHERE '+where,tuple(params)


def insert_values(values):
    identifier,site,slug,name,settings=values
    layout,rules=split(settings)
    data=dict(id=identifier,site_id=site,slug=slug,name=name,settings=layout,revision=1)|rules
    return 'INSERT INTO events ('+','.join(data)+') VALUES ('+','.join('?' for _ in data)+')',tuple(data.values())


def migrate(app,db,connection):
    columns={r[0] for r in db.execute(connection,'SELECT * FROM events LIMIT 0').description}
    declarations={'rule_presence':'BIGINT NOT NULL DEFAULT 0','rule_storage_version':'INTEGER NOT NULL DEFAULT 0'}|{'rule_'+k:('TEXT' if k=='offline_text' else 'INTEGER') for k in FIELDS}
    for name,definition in declarations.items():
        if name not in columns:db.execute(connection,f'ALTER TABLE events ADD COLUMN {name} {definition}')
    rows=db.execute(connection,'SELECT id,settings FROM events WHERE rule_storage_version=0').fetchall()
    for row in rows:
        db.execute(connection,'UPDATE events SET settings=? WHERE id=?',(row['settings'],row['id']))
    connection.commit()
