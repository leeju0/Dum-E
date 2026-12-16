"""JSON-line entry point for the model worker processes."""

import json
import os
import sys
import traceback

if not __package__:
    # Support running this file directly as well as python -m backend.chat_worker.
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import chat, profile, summary, web
from backend.common import WorkerError
from backend.embedding import EmbeddingWorker
from backend.runtime import ModelRuntime
from backend.speech import SpeechWorker


class ChatWorker(ModelRuntime):
    def chat(self, messages, assistant_name, on_delta=None, memories=None, current_time=None,
             profile=None, web=None, cancel_path=None):
        return chat.chat(self, messages, assistant_name, on_delta, memories, current_time,
                         profile, web, cancel_path)

    def plan_search(self, messages, now, cancel_path):
        return web.plan_search(self, messages, now, cancel_path)

    def summarize_web(self, question, query, pages, cancel_path):
        return web.summarize_web(self, question, query, pages, cancel_path)

    def summarize(self, user_input, assistant_output, cancel_path, allow_quotes=True):
        return summary.summarize(self, user_input, assistant_output, cancel_path, allow_quotes)

    def extract_profile(self, user_input, existing_items, cancel_path, recent=()):
        return profile.extract_profile(self, user_input, existing_items, cancel_path, recent)

    def synthesize_profile(self, category, tag, observations, cancel_path):
        return profile.synthesize_profile(self, category, tag, observations, cancel_path)


def run():
    # Preserve the JSON output channel even if a native library writes to stdout.
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as protocol:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        mode = sys.argv[1] if len(sys.argv) > 1 else "chat"
        worker = {"chat": ChatWorker, "embedding": EmbeddingWorker, "speech": SpeechWorker}[mode]()

        def send(message):
            print(json.dumps(message, ensure_ascii=False), file=protocol, flush=True)

        for line in sys.stdin:
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise WorkerError("INVALID_REQUEST")
                match request.get("command"):
                    case "load":
                        result = worker.load(request.get("path"))
                    case "transcribe" if isinstance(worker, SpeechWorker):
                        result = worker.transcribe(request.get("pcm"))
                    case "chat" if isinstance(worker, ChatWorker):
                        result = worker.chat(
                            request.get("messages"), request.get("assistantName"),
                            lambda text: send({"delta": text}),
                            request.get("memories"),
                            request.get("currentTime"),
                            request.get("profile"), request.get("web"), request.get("cancelPath"),
                        )
                    case "plan_search" if isinstance(worker, ChatWorker):
                        result = worker.plan_search(request["messages"], request["now"], request["cancelPath"])
                    case "summarize_web" if isinstance(worker, ChatWorker):
                        result = worker.summarize_web(
                            request["question"], request["query"], request["pages"], request["cancelPath"],
                        )
                    case "hd_index_key" if isinstance(worker, EmbeddingWorker):
                        result = worker.hd_index_key
                    case "embed_hd" if isinstance(worker, EmbeddingWorker):
                        result = worker.embed_hd(
                            request.get("text"), request.get("isQuery"), request.get("cancelPath"),
                        )
                    case "summarize" if isinstance(worker, ChatWorker):
                        result = worker.summarize(
                            request.get("userInput"), request.get("assistantOutput"),
                            request.get("cancelPath"), request.get("allowQuotes", True),
                        )
                    case "extract_profile" if isinstance(worker, ChatWorker):
                        result = worker.extract_profile(
                            request.get("userInput"), request.get("existingItems"), request.get("cancelPath"),
                            request.get("recentUserMessages", []),
                        )
                    case "synthesize_profile" if isinstance(worker, ChatWorker):
                        result = worker.synthesize_profile(
                            request.get("category"), request.get("tag"),
                            request.get("observations"), request.get("cancelPath"),
                        )
                    case _:
                        raise WorkerError("INVALID_REQUEST")
                response = {"result": result}
            except WorkerError as error:
                response = {"error": str(error)}
            except Exception:
                traceback.print_exc(file=sys.stderr)
                response = {"error": "GENERATION_FAILED"}
            send(response)


if __name__ == "__main__":
    run()
