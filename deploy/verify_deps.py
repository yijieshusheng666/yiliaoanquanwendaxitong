import sys
print("Python:", sys.version.split()[0])
ok = True
for mod in ["torch", "chromadb", "langchain", "sentence_transformers",
            "fastapi", "uvicorn", "pydantic", "rank_bm25", "openai"]:
    try:
        m = __import__(mod)
        v = getattr(m, "__version__", "-")
        print(f"  OK   {mod:24s} {v}")
    except Exception as e:
        print(f"  FAIL {mod:24s} {type(e).__name__}: {e}")
        ok = False

try:
    import torch
    print("\ntorch 版本:", torch.__version__)
    assert "+cpu" in torch.__version__, "装成了 CUDA 版！"
    import pathlib
    nv = list(pathlib.Path(torch.__file__).parent.parent.glob("nvidia*"))
    print("nvidia 依赖:", len(nv), "个（应为 0）")
    assert not nv
    print("=> CPU 版校验通过")
except AssertionError as e:
    print("!! 校验失败:", e)
    ok = False

print("\n结论:", "全部正常" if ok else "存在问题")