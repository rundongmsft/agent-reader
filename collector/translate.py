"""Use a pinned, local translation model only if new English posts need it."""
import hashlib
import os
import re
import socket
import subprocess
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import requests

from content import translation_pairs


ENGINE = "https://github.com/ggml-org/llama.cpp/releases/download/b13548/llama-b13548-bin-ubuntu-x64.tar.gz"
ENGINE_SHA = "ea0c732567beda2c65be51c31c452db904b911b94f651e3f4c03e265969bb727"
MODEL = ("https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/"
         "02969629feae5b30a9c084179517a5de188f8862/Hy-MT3-1.8B-Q4_K_M.gguf")
MODEL_SHA = "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"
PROMPT = """参考下面的翻译：
agent 翻译成 智能体
agentic 翻译成 智能体
multi-agent 翻译成 多智能体
large language model 翻译成 大语言模型
model context protocol 翻译成 模型上下文协议
tool calling 翻译成 工具调用
context engineering 翻译成 上下文工程

将以下文本翻译为简体中文，注意只需要输出翻译后的结果，不要额外解释：

"""


def fetch(url, expected, path):
    with requests.get(url, stream=True, timeout=(12, 120)) as response:
        response.raise_for_status()
        checksum = hashlib.sha256()
        with path.open("wb") as output:
            for chunk in response.iter_content(1024 * 1024):
                checksum.update(chunk)
                output.write(chunk)
    if checksum.hexdigest() != expected:
        raise ValueError("Downloaded file did not pass verification")


@contextmanager
def model_server():
    """Start the CPU build of llama.cpp on the Linux runner for this update only."""
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        fetch(ENGINE, ENGINE_SHA, folder / "engine.tar.gz")
        with tarfile.open(folder / "engine.tar.gz") as archive:
            archive.extractall(folder, filter="data")
        exe = next(folder.rglob("llama-server"))
        model = folder / "translation.gguf"
        fetch(MODEL, MODEL_SHA, model)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        command = [
            str(exe), "--model", str(model), "--host", "127.0.0.1", "--port", str(port),
            "-np", "3", "-c", "9216", "-ngl", "0", "--jinja", "--offline",
            "--no-webui", "--no-context-shift",
        ]
        env = {"LD_LIBRARY_PATH": str(exe.parent), "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
        process = subprocess.Popen(command, cwd=exe.parent, env=env, stderr=subprocess.DEVNULL)
        try:
            for _ in range(90):
                if process.poll() is not None:
                    raise RuntimeError("Translation engine did not start")
                try:
                    if requests.get(address + "/health", timeout=2).ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(1)
            else:
                raise TimeoutError("Translation engine timed out")
            yield address
        finally:
            process.terminate()
            process.wait(timeout=30)


def translate(text, address):
    if len(text) > 1800:
        stops = [m.end() for m in re.finditer(r"[.?!]\s+", text[:1800])]
        split = stops[-1] if stops else max(900, text.rfind(" ", 0, 1800))
        return translate(text[:split].strip(), address) + translate(text[split:].strip(), address)
    response = requests.post(address + "/v1/chat/completions", json={
        "messages": [{"role": "user", "content": PROMPT + text}],
        "temperature": 0, "max_tokens": min(1350, len(text) + 100),
    }, timeout=(6, 280))
    response.raise_for_status()
    choice = response.json()["choices"][0]
    result = choice["message"]["content"].strip()
    if choice["finish_reason"] != "stop" or not result or re.search(r"(.{12,50})\1\1", result):
        raise ValueError("Incomplete translation")
    if len(text) > 120 and not re.search("[一-鿿]", result):
        raise ValueError("Missing Chinese translation")
    return result


def translate_article(article, address):
    pairs = list(translation_pairs(article))
    texts = list(dict.fromkeys([article.title, *(text for _, _, text in pairs)]))
    with ThreadPoolExecutor(3) as pool:
        translations = dict(zip(texts, pool.map(lambda text: translate(text, address), texts)))
    article.chinese = translations[article.title]
    for target, key, text in pairs:
        target[key] = translations[text]
    article.mode = "local"
