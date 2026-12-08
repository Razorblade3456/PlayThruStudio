"""Validation, diagnostics and bounded recovery for local model responses."""
import activity
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

log=logging.getLogger('playthru.ai')


class ResponseError(ValueError):
    pass


class ServiceError(ResponseError):
    pass


def setup(folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    handler=RotatingFileHandler(folder/'ai-diagnostics.log',maxBytes=1024**2,backupCount=2,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(process)d %(levelname)s %(message)s'))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def parse(raw):
    def invalid(name):
        raise ValueError(f'Invalid JSON numeric constant: {name}')
    return json.loads(raw,parse_constant=invalid)


def validate(value,schema,path='$'):
    kind=schema.get('type')
    expected={'object':dict,'array':list,'integer':int,'string':str}
    if kind in expected and type(value) is not expected[kind]:
        raise ResponseError(f'{path} must be {kind}')
    if 'enum' in schema and value not in schema['enum']:
        raise ResponseError(f'{path} is outside the permitted values')
    if kind=='object':
        props=schema.get('properties',{})
        if any(key not in value for key in schema.get('required',[])):
            raise ResponseError(f'{path} lacks a required field')
        if schema.get('additionalProperties') is False and value.keys()-props.keys():
            raise ResponseError(f'{path} has unexpected fields')
        for key in value.keys() & props.keys():validate(value[key],props[key],path+'.'+key)
    elif kind=='array':
        if len(value)>schema.get('maxItems',256):
            raise ResponseError(f'{path} has too many items')
        for i,entry in enumerate(value):validate(entry,schema.get('items',{}),f'{path}[{i}]')
    elif kind=='integer':
        if not schema.get('minimum',value)<=value<=schema.get('maximum',value):
            raise ResponseError(f'{path} is outside the permitted range')
    return value


def assemble(chunks):
    parts=[];last=None
    for entry in chunks:
        if not isinstance(entry,dict):
            raise ResponseError('Invalid Ollama stream record')
        if entry.get('error'):
            error=str(entry['error'])
            if any(word in error.lower() for word in ('out of memory','failed to allocate','requires more system memory')):
                raise ValueError(error)
            raise ServiceError(error)
        part=entry.get('response','')
        if not isinstance(part,str):
            raise ResponseError('Invalid Ollama response fragment')
        parts.append(part)
        last=entry
        if entry.get('done') is True:break
    if not last or last.get('done') is not True:
        raise ResponseError('Ollama stream ended before its completion record (done=False)')
    return {**last,'response':''.join(parts)}


def structured(generate,model,prompt,schema,images,low,screenshots,stage,retry_prompt=None):
    for attempt,budget in enumerate((640,768,896),1):
        try:
            if attempt==1:
                request=prompt
            else:
                request=(retry_prompt or prompt)+'\nReturn only the schema fields. Use a short title and a single factual sentence. Use the provided IDs.'
            reply=generate(model,request,images,schema,low,screenshots,budget)
            reason=reply.get('done_reason')
            info=(reply.get('done'),reason,reply.get('eval_count'),budget)
            log.info('stage=%s model=%s attempt=%s done=%s reason=%s tokens=%s limit=%s',
                     stage,model,attempt,*info)
            if reply.get('done') is not True or reason not in (None,'stop'):
                raise ResponseError(f'Model did not finish its answer: {reason or "missing completion"}')
            raw=reply.get('response','')
            result=validate(parse(raw),schema)
            return result
        except ServiceError as error:
            activity.emit('Ollama / Qwen',f'{stage}: {error}','warning')
            log.warning('stage=%s model=%s attempt=%s transport=%s',stage,model,attempt,error)
            raise
        except (ResponseError,ValueError,TypeError) as error:
            if isinstance(error,ValueError) and not isinstance(error,(ResponseError,json.JSONDecodeError)) and any(
                text in str(error).lower() for text in ('out of memory','requires more system memory','failed to allocate')):
                raise
            activity.emit('Ollama / Qwen',f'{stage} · attempt {attempt}: {error}','warning')
            log.warning('stage=%s model=%s attempt=%s response_error=%s',stage,model,attempt,error)
    raise ResponseError('Ollama did not return a complete, valid result after three attempts.')

