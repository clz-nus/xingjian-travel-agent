import os
from pathlib import Path
from dotenv import dotenv_values
ROOT = Path(__file__).resolve().parents[1]
def values():
    file_values = dotenv_values(ROOT / '.env')
    return {**{k: v for k,v in file_values.items() if v}, **{k:v for k,v in os.environ.items() if v}}
if __name__ == '__main__':
    config = values()
    for name in ('AMAP_JS_API_KEY','AMAP_JS_SECURITY_CODE','AMAP_WEB_SERVICE_KEY','OPENAI_API_KEY'):
        value = config.get(name, '')
        valid = bool(value) and not any(s in value for s in ('填写','你的','生成的'))
        print(name + ': ' + ('configured' if valid else 'MISSING'))
