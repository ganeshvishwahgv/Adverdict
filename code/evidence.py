from pathlib import Path
import csv, sqlite3, json, re
from collections import defaultdict
from functools import cache
from PIL import Image
import imageio_ffmpeg as ff
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'dataset'

def rows(name):
    with (DATA/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def index(table,key):
    db=sqlite3.connect((DATA/(table+'.sqlite')).as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    out=defaultdict(list)
    for row in db.execute('select * from '+table):
        out[row[key]].append(dict(row))
    db.close()
    return out

scopes=index('case_scopes','case_id')
ads=index('ads','ad_id')
delivery=index('delivery_report','scope_id')
limits=index('ad_limits','scope_id')
reports={k:index(k,'delivery_id') for k in ['outcome_reports','secondary_reports','ab_tests','video_segment_metrics']}
briefs={}
for f in (DATA/'campaign_briefs').glob('*.md'):
    content=f.read_text(encoding='utf8')
    briefs[re.search(r'campaign_\d+',content)[0]]=content
requests=rows('marketing_requests.csv')
samples=rows('sample_marketing_requests.csv')
encoder=TfidfVectorizer(stop_words='english',ngram_range=(1,2)).fit(
    list(briefs.values())+[r['question'] for r in requests]+[a[0]['ad_copy'] or '' for a in ads.values()])

def retrieve(r):
    lines=[l for l in briefs[r['campaign_id']].splitlines() if len(l)>35]
    score=encoder.transform(lines)@encoder.transform([r['question']]).T
    return lines[int(score.toarray().argmax())]

import onnxruntime as ort
from tokenizers import Tokenizer
import hashlib
MODELS=ROOT/'models'
hashes={'text_model_quantized.onnx': '73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a', 'tokenizer.json': 'f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd', 'vision_model_quantized.onnx': '583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299'}
usage={'text_calls':0,'tokens':0,'vision_calls':0,'frames':0}
labels=['a close-up product shot','a person demonstrating a product','a phone screen showing an app','an advertisement dominated by text','a scene outdoors','a food or drink close-up','a person wearing clothing','a retail store display']
@cache
def clip():
    from urllib.request import urlopen
    MODELS.mkdir(exist_ok=True)
    for name,digest in hashes.items():
        path=MODELS/name
        if not path.exists():
            remote=('onnx/' if name.endswith('.onnx') else '')+name
            with urlopen('https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/'+remote,timeout=180) as response:
                data=response.read()
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError('Model download checksum mismatch: '+name)
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError('Model checksum mismatch: '+name)
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=3
    def model(kind):
        return ort.InferenceSession(str(MODELS/(kind+'_model_quantized.onnx')),opts,providers=['CPUExecutionProvider'])
    tok=Tokenizer.from_file(str(MODELS/'tokenizer.json'))
    text=model('text')
    embeddings=[]
    for label in labels:
        ids=tok.encode(label).ids
        usage['tokens']+=len(ids)
        usage['text_calls']+=1
        embeddings.append(text.run(None,{'input_ids':np.array([ids],dtype=np.int64)})[0][0])
    return model('vision'),np.asarray(embeddings)/np.linalg.norm(embeddings,axis=1,keepdims=True)

def classify(frames):
    vision,emb=clip()
    arr=np.stack([np.array(Image.fromarray(f).resize((224,224),Image.Resampling.BICUBIC)) for f in frames])
    arr=(arr/255-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711]
    vectors=vision.run(None,{'pixel_values':arr.transpose(0,3,1,2).astype('float32')})[0]
    usage['vision_calls']+=1
    usage['frames']+=len(frames)
    scores=vectors@emb.T/np.linalg.norm(vectors,axis=1,keepdims=True)
    return [labels[i] for i in scores.argmax(axis=1)]

@cache
def inspect(path):
    if not path:
        return {}
    if len(path.splitlines())>1:
        return {'slides':[inspect(x) for x in path.splitlines()]}
    p=DATA/path
    if p.suffix=='.mp4':
        stream=ff.read_frames(str(p),output_params=['-vf','fps=1,scale=96:96','-frames:v','8'])
        info=next(stream)
        frames=[np.frombuffer(b,dtype=np.uint8).reshape(96,96,3) for b in stream]
        w,h=info['source_size']
    else:
        with Image.open(p) as im:
            w,h=im.size
            frames=[np.asarray(im.convert('RGB').resize((96,96)))]
    result={'size':f'{w} x {h}','type':p.suffix[1:]}
    if len(frames)>1:
        delta=np.abs(np.diff(np.array(frames,dtype=float),axis=0)).mean(axis=(1,2,3))
        result['transition']=int(delta.argmax())+1
    if frames:
        result['tags']=classify(frames)
    return result

def latest(table,d,r,**filters):
    pool=[x for x in reports[table][d] if x['reported_on']<=r['as_of']
          and all(x[k]==v for k,v in filters.items())]
    return max(pool,key=lambda x:x['reported_on'],default={})

def placements(r):
    for s in scopes[r['case_id']]:
        for d in delivery[s['scope_id']]:
            a=ads[d['ad_id']][0]
            if d['delivery_date']>r['as_of'] or a['campaign_id']!=r['campaign_id'] or a['ad_source']!='campaign':
                continue
            key=d['delivery_id']
            cap=max((l for l in limits[s['scope_id']] if l['ad_id']==a['ad_id']
                     and max(l['effective_on'],l['reported_on'])<=r['as_of']),
                    key=lambda l:(l['effective_on'],l['reported_on']),default={})
            yield s,d,a,cap,latest('outcome_reports',key,r,event=r['success_event'],stage='outcome'),latest('secondary_reports',key,r,metric=r['secondary_metric']),latest('ab_tests',key,r)
