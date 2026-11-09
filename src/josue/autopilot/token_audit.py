"""Tokenizer-only audit of a verified SFT export. No weights or training APIs."""
import importlib.metadata
import json
import math
import sys
from pathlib import Path

from .controller import encoded
from .proposal import EvidenceReader, require, sha
from .sft import check as check_sft

MODEL = 'local_models/qwen2.5-coder-3b-4bit'
FILES = ('tokenizer.json', 'tokenizer_config.json', 'special_tokens_map.json',
         'added_tokens.json', 'config.json')
LIMITS = (256, 512, 768, 1024, 1536, 2048)


def load_tokenizer(path):
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True,
                    trust_remote_code=False, use_fast=True,
                    tokenizer_file=str(path/'tokenizer.json'))
    require(tokenizer.is_fast, 'A local fast tokenizer is required')
    return tokenizer


def cut_metrics(total, prompt, eos_index, limit):
    """Indices refer to the exact full templated sequence, not character estimates."""
    require(0 < prompt <= eos_index < total and limit > 0, 'Invalid token boundaries')
    kept = min(total, limit)
    body = eos_index-prompt
    kept_body = max(0, min(kept, eos_index)-prompt)
    if kept == total:
        status = 'complete'
    elif kept <= prompt:
        status = 'no_assistant_content'
    elif kept < eos_index:
        status = 'partial_assistant_content'
    elif kept == eos_index:
        status = 'answer_intact_eos_missing'
    else:
        status = 'trailing_template_only'
    return {'limit': limit, 'exceeds_limit': total > limit, 'status': status,
            'assistant_content_tokens_lost': body-kept_body,
            'assistant_content_tokens_kept': kept_body,
            'masked_target_positions_kept': max(0, kept-prompt),
            'assistant_eos_kept': kept > eos_index}


def analyze_record(tokenizer, record, metadata):
    messages = record['messages']
    require([m['role'] for m in messages] == ['system','user','assistant'], 'Unexpected SFT roles')
    for message in messages:
        require(not any(t in message['content'] for t in tokenizer.all_special_tokens),
                'Special control token embedded in SFT content')
    # These calls reproduce the installed ChatDataset.process and mask_prompt offset.
    tokens = tokenizer.apply_chat_template(messages, tools=None, return_dict=False)
    prompt = tokenizer.apply_chat_template(messages[:-1], tools=None,
                                           add_generation_prompt=True, return_dict=False)
    rendered = tokenizer.apply_chat_template(messages, tools=None, tokenize=False,
                                             add_generation_prompt=False)
    require(isinstance(tokens,list) and all(type(t) is int for t in tokens), 'Expected plain token IDs')
    require(tokens[:len(prompt)] == prompt, 'Assistant generation prefix is not a prefix of the full sequence')
    require(tokens == tokenizer.encode(rendered, add_special_tokens=False), 'Template encoding mismatch')
    decoded = tokenizer.decode(tokens, skip_special_tokens=False, clean_up_tokenization_spaces=False)
    require(decoded == rendered, 'Template/tokenizer round-trip changed content')
    eos = tokenizer.eos_token_id
    require(eos is not None and rendered.endswith(tokenizer.eos_token+'\n'), 'Expected Qwen end marker/newline')
    eos_index = max(index for index, token in enumerate(tokens) if token == eos)
    require(eos_index >= len(prompt) and tokens.count(eos) == 3, 'Unexpected conversation end markers')
    body = tokenizer.decode(tokens[len(prompt):eos_index], skip_special_tokens=False,
                            clean_up_tokenization_spaces=False)
    require(body == messages[-1]['content'], 'Assistant token span does not preserve the reference')
    return {'id':metadata['id'],'split':metadata['split'],'row_index':metadata['row_index'],
            'language':metadata['language'],'record_sha256':metadata['record_sha256'],
            'total_tokens':len(tokens),'prompt_tokens':len(prompt),
            'assistant_content_tokens':eos_index-len(prompt), 'assistant_eos_index':eos_index,
            'trailing_tokens':len(tokens)-eos_index-1,
            'full_token_ids_sha256':sha(encoded(tokens)), 'rendered_sha256':sha(rendered.encode()),
            'prefix_matches':True,'round_trip_matches':True,'assistant_span_matches':True,
            'limits':[cut_metrics(len(tokens),len(prompt),eos_index,n) for n in LIMITS]}


def summarize(rows):
    require(bool(rows),'Empty token audit')
    values = sorted(row['total_tokens'] for row in rows)
    distributions = {}
    for split in ('train','valid','all'):
        selected = [r for r in rows if split=='all' or r['split']==split]
        lengths = sorted(r['total_tokens'] for r in selected)
        distributions[split] = {'count':len(lengths), 'min':min(lengths), 'max':max(lengths),
                                'mean':sum(lengths)/len(lengths),
                                'p95_nearest_rank':lengths[math.ceil(.95*len(lengths))-1]}
    limits = []
    for limit in LIMITS:
        checks = [next(c for c in row['limits'] if c['limit']==limit) for row in rows]
        limits.append({'limit':limit,'exceeded':sum(c['exceeds_limit'] for c in checks),
                       'partial_or_missing_assistant':sum(c['assistant_content_tokens_lost']>0 for c in checks),
                       'no_assistant_content':sum(c['status']=='no_assistant_content' for c in checks),
                       'eos_lost':sum(not c['assistant_eos_kept'] for c in checks),
                       'assistant_content_tokens_lost':sum(c['assistant_content_tokens_lost'] for c in checks)})
    covering = next((n for n in LIMITS if n>=max(values)),None)
    return {'distributions':distributions,'limits':limits,'smallest_tested_covering_limit':covering,
            'longest_ids':[r['id'] for r in rows if r['total_tokens']==max(values)]}


def audit_tokens(root,budget,export_id,tokenizer_factory=load_tokenizer):
    root = Path(root).resolve(strict=True)
    manifest = check_sft(root,export_id)
    reader = EvidenceReader(root,budget)
    export_prefix = 'local_sft_'+export_id+'/'
    sft_manifest_raw = reader.read(export_prefix+'manifest.json')
    audit_raw = reader.read(export_prefix+'audit.jsonl')
    links = [json.loads(line) for line in audit_raw.splitlines() if line.strip()]
    data = {}
    for split in ('train','valid'):
        raw = reader.read(export_prefix+split+'.jsonl')
        require(sha(raw)==manifest['files'][split+'.jsonl']['sha256'],'SFT changed after validation')
        data[split] = [json.loads(line) for line in raw.splitlines() if line.strip()]
    artifacts, configs = {}, {}
    for name in FILES:
        raw = reader.read(MODEL+'/'+name)
        artifacts[name] = {'bytes':len(raw),'sha256':sha(raw)}
        if name != 'tokenizer.json':
            configs[name] = json.loads(raw)
    config = configs['tokenizer_config.json']; model_config = configs['config.json']
    require(config.get('tokenizer_class')=='Qwen2Tokenizer' and not config.get('auto_map')
            and model_config.get('model_type')=='qwen2' and not model_config.get('auto_map'),
            'Only the installed standard Qwen2 tokenizer is allowed; no remote code')
    require(isinstance(config.get('chat_template'),str),'Missing chat template')
    tokenizer = tokenizer_factory(root/MODEL)
    require(tokenizer.eos_token==config['eos_token'],'EOS/config mismatch')
    rows = []
    for link in links:
        record = data[link['split']][link['row_index']]
        require(sha(encoded(record))==link['record_sha256'],'Audit/record mismatch')
        rows.append(analyze_record(tokenizer,record,link))
    require(len(rows)==56,'Expected all 56 SFT records')
    summary = summarize(rows)
    forbidden = [name for name in sys.modules if name.split('.')[0] in ('mlx','mlx_lm','torch','tensorflow','flax')]
    require(not forbidden,'A weight backend was unexpectedly imported')
    versions = {name:importlib.metadata.version(name) for name in ('transformers','tokenizers','jinja2','mlx-lm')}
    distribution = importlib.metadata.distribution('mlx-lm')
    source_hashes = {}
    for name in ('tuner/datasets.py','tuner/trainer.py','lora.py'):
        path = Path(distribution.locate_file('mlx_lm/'+name))
        require(path.is_file() and path.stat().st_size<=512*1024,'Missing or oversized installed MLX source')
        source_hashes[name] = sha(path.read_bytes())
    return {'status':'ok','errors':[],'export_id':export_id,'tokenizer_only':True,
            'weights_loaded':False,'training_performed':False,'inference_performed':False,
            'sft_manifest_sha256':sha(sft_manifest_raw),'tokenizer_artifacts':artifacts,
            'chat_template_sha256':sha(config['chat_template'].encode()),
            'versions':versions,'installed_mlx_source_sha256':source_hashes,
            'context_metadata':{'tokenizer_declared_max':config.get('model_max_length'),
                                'model_config_max':model_config.get('max_position_embeddings'),
                                'hardware_fit':'NO MEDIDO'},
            'backend_modules_imported':forbidden,'records':rows,'token_summary':summary,
            'proposed_training_configuration':{
                'training_authorized':False,'max_seq_length_candidate':summary['smallest_tested_covering_limit'],
                'batch_size_candidate':1,'num_layers_candidate':4,'lora_rank_candidate':8,
                'learning_rate_candidate':1e-5,'mask_prompt_candidate':True,
                'iterations':None,'memory_training':'NO MEDIDO','resource_approval':'PENDING'},
            'limitations':['Counts reproduce installed ChatDataset tokenization; no trainer/model was executed.',
                           'Token-count coverage is not proof of training memory fit or model improvement.',
                           'Evidence-chain validation and tokenizer/SFT artifact reads each have their existing bounded read budget.']}
