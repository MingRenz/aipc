import json

class JsonLoad:
    @staticmethod
    def load_json(file_path):
        with open(file_path,'r',encoding='utf-8') as f:
            data=f.read()
        return json.loads(data)
    @staticmethod
    def load_jsonl(file_path):
        res=[]
        with open(file_path,'r',encoding='utf-8') as f:
            datas=f.readlines()

        for data in datas:
            if data.strip() == "":
                continue
            res.append(json.loads(data))
        return res

if __name__ == '__main__':
    res=JsonLoad().load_json('../agent/sample_trace.json')
    res=JsonLoad().load_jsonl('../data/tasks.jsonl')
    print(res)