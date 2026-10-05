"""Local HTTP protocol fixture only. No model, credentials, external requests or accuracy claim."""
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

MODEL='isolated-text-transport-conformance'


def response_for(snapshot):
    raw=snapshot['raw_text']
    boundary=raw.find('，')
    text=raw if boundary<0 else raw[:boundary]
    amount='80方'
    position=raw.find(amount)
    item={'kind':'quantity_report' if position>=0 else 'activity_note','description':'synthetic protocol-only proposal',
        'quantity':'80' if position>=0 else None,'unit':'方' if position>=0 else None,
        'quantity_span':{'start':position,'end':position+len(amount),'text':amount} if position>=0 else None,
        'text_span':{'start':0,'end':len(text),'text':text},
        'task_candidates':[{'task_id':task['id'],'reason_codes':[]} for task in snapshot.get('tasks',[])[:3]]}
    items=[item]
    if boundary>=0:
        items.append({'kind':'safety_clue','description':'synthetic clue','quantity':None,'unit':None,
            'text_span':{'start':boundary+1,'end':len(raw),'text':raw[boundary+1:]},'task_candidates':[]})
    if '[invalid]' in raw: item['quantity']='999'
    return {'schema_version':'capture-ai-v1','items':items}


def start():
    events=[]
    output=Path('../../output/upgrade/text-transport-conformance.json')
    output.parent.mkdir(parents=True,exist_ok=True)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            if self.path!='/v1/chat/completions': self.send_error(404);return
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=100000: self.send_error(413);return
            body=self.rfile.read(size)
            data=json.loads(body)
            assert data['model']==MODEL and data['max_tokens'] in (2000,2400)
            assert data['response_format']=={'type':'json_object'} and len(data['messages'])==2
            assert 'tools' not in data
            if isinstance(data['messages'][1]['content'],list):
                import base64
                from io import BytesIO
                from PIL import Image
                parts=data['messages'][1]['content']
                assert data['max_tokens']==2000 and len(parts)==4
                snapshot=json.loads(parts[0]['text'])
                image=snapshot['image']
                assert parts[1]['text']=='image_id='+image['id']
                raw=base64.b64decode(parts[2]['image_url']['url'].split(',',1)[1],validate=True)
                assert hashlib.sha256(raw).hexdigest()==image['sha256']
                with Image.open(BytesIO(raw)) as decoded:
                    # These are explicitly synthetic color fixtures, NOT visual recognition.
                    marker=decoded.convert('RGB').getpixel((0,0))
                if marker==(9,8,7) or marker==(40,80,120) and snapshot['checks']==['access']:
                    self.send_error(503,'synthetic protocol transport failure');return
                if marker==(10,20,30):clues=[]
                else:
                    clues=[{'category':'quality','check':snapshot['checks'][0],'image_id':image['id'],
                        'description':'合成协议线索：表面痕迹待核','evidence_text':'合成颜色夹具，仅验证原图传输',
                        'limitations':'此为协议夹具，不证明现场风险或模型准确率','suggested_check':'由既有岗位人工核对'}]
                content=json.dumps({'clues':clues},ensure_ascii=False)
            elif data['max_tokens']==2000:
                snapshot=json.loads(data['messages'][1]['content'])
                assert len(snapshot['tasks'])<=20 and 'price' not in json.dumps(snapshot)
                # Deliberately delayed synthetic reply exercises a user's edits while waiting.
                if '[slow]' in snapshot['raw_text']: time.sleep(2)
                content=json.dumps(response_for(snapshot),ensure_ascii=False)
            else:
                snapshot=json.loads(data['messages'][1]['content'].split('===== 冻结上下文 =====',1)[1])
                selected=[row['measurement_id'] for row in snapshot['measurements'] if row['role'] in ('internal_value','internal_value_known_subtotal')][:3]
                if not selected: selected=[row['measurement_id'] for row in snapshot['measurements']][:1]
                assert selected
                claims=[{'section':'summary','kind':'fact','text':'','fact_ids':[],'measurement_ids':selected},
                    {'section':'next_plan','kind':'proposal','text':'建议核对剩余工作安排。','fact_ids':[],'measurement_ids':selected[:1]}]
                plan=[row['fact_id'] for row in snapshot['facts'] if row['source_kind']=='p6_assessment' and row['field']=='task_name']
                if plan: claims.append({'section':'summary','kind':'fact','text':'','fact_ids':plan,'measurement_ids':[]})
                content=json.dumps({'claims':claims},ensure_ascii=False)
            result={'model':MODEL,'choices':[{'message':{'content':content},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':123,'completion_tokens':45,'total_tokens':168}}
            events.append({'request_sha256':hashlib.sha256(body).hexdigest(),'request_id_not_in_prompt':
                'request_id' not in snapshot,'fixture_only':True,'model':MODEL})
            output.write_text(json.dumps({'scope':'local HTTP conformance fixture; no actual AI model',
                'events':events,'real_model_accuracy_evaluated':False},indent=2),encoding='utf-8')
            encoded=json.dumps(result,ensure_ascii=False).encode('utf-8')
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(encoded)))
            self.end_headers();self.wfile.write(encoded)
    server=ThreadingHTTPServer(('127.0.0.1',8161),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    return server
