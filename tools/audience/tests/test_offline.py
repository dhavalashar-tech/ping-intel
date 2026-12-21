import json, sys, httpx2 as httpx, anthropic, requests
import pathlib; ROOT=pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
from yt_feedback import youtube, analyze
# --- video id parsing
for u in ["https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1","https://youtu.be/dQw4w9WgXcQ","https://youtube.com/shorts/dQw4w9WgXcQ","dQw4w9WgXcQ"]:
    assert youtube.extract_video_id(u)=="dQw4w9WgXcQ",u
# --- mocked YouTube pagination
pages=[{"items":[{"snippet":{"totalReplyCount":1,"topLevelComment":{"id":f"t{i}","snippet":{"authorDisplayName":"a","textOriginal":f"hi {i}","likeCount":i,"publishedAt":"x"}}},"replies":{"comments":[{"id":f"r{i}","snippet":{"textOriginal":"reply","likeCount":0}}]}} for i in range(100)],"nextPageToken":"p2"},
       {"items":[{"snippet":{"totalReplyCount":0,"topLevelComment":{"id":"last","snippet":{"textOriginal":"end","likeCount":0}}}}]}]
class R:
    def __init__(s,d,code=200): s.d=d; s.status_code=code; s.text=json.dumps(d)
    def json(s): return s.d
class S:
    calls=[]
    def get(s,url,params,timeout):
        S.calls.append(params); return R(pages[len(S.calls)-1])
cs=youtube.fetch_comments("dQw4w9WgXcQ","K",max_comments=1000,session=S())
assert len(cs)==201 and S.calls[1]["pageToken"]=="p2", len(cs)
class E:
    def get(s,*a,**k): return R({"error":{"message":"disabled","errors":[{"reason":"commentsDisabled"}]}},403)
try: youtube.fetch_comments("dQw4w9WgXcQ","K",session=E()); assert False
except youtube.YouTubeError as e: print("error msg ok:",e)
# --- mocked Claude API: check request body and parsing
sent={}
canned=open(str(ROOT/"sample")+"/analysis.json").read()
def handler(req):
    sent["body"]=json.loads(req.content); sent["headers"]=dict(req.headers)
    return httpx.Response(200,json={"id":"msg_1","type":"message","role":"assistant","model":"claude-opus-5-5","content":[{"type":"text","text":canned}],"stop_reason":"end_turn","stop_sequence":None,"usage":{"input_tokens":1234,"output_tokens":567}})
client=anthropic.Anthropic(api_key="test",http_client=httpx.Client(transport=httpx.MockTransport(handler)))
data=json.load(open(str(ROOT/"sample")+"/comments.json"))
comments=[youtube.Comment(**c) for c in data["comments"]]
rep,lookup,usage=analyze.analyze_comments(data["video"],comments,client=client)
b=sent["body"]
print("model",b["model"],"| fallbacks",b.get("fallbacks"),"| effort",b["output_config"].get("effort"),"| format",b["output_config"]["format"]["type"],"| beta",sent["headers"].get("anthropic-beta"))
print("parsed themes:",len(rep.themes),"usage",usage)
print("ALL OK")

