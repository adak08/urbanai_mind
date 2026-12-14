"""Local CPU inference for the Sentence Transformers report encoder."""

import logging
from hashlib import file_digest
from pathlib import Path
from threading import Lock

MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
MODEL_FILE = "onnx/model_quint8_avx2.onnx"
MODEL_SHA256 = "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f"
TOKENIZER_SHA256 = "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8"
MODEL_VERSION = f"{MODEL_ID}@{MODEL_REVISION}:quint8-avx2"
LOGGER = logging.getLogger(__name__)


class ReportEmbedder:
    def __init__(self, model_path: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_file = model_path / MODEL_FILE
        tokenizer_file = model_path / "tokenizer.json"
        for path, digest in ((model_file, MODEL_SHA256), (tokenizer_file, TOKENIZER_SHA256)):
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Report embedding artifact checksum does not match its pinned revision")
        self._np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self._model = ort.InferenceSession(
            str(model_file), sess_options=options, providers=["CPUExecutionProvider"],
        )
        self._tokenizer = Tokenizer.from_file(str(tokenizer_file))
        pad_id = self._tokenizer.token_to_id("<pad>")
        if pad_id is None:
            raise ValueError("The report tokenizer does not define <pad>")
        self._tokenizer.enable_padding(pad_id=pad_id, pad_token="<pad>")
        self._tokenizer.enable_truncation(max_length=128)
        self._inputs = {item.name for item in self._model.get_inputs()}
        self._lock = Lock()

    def _encode(self, texts: list[str]):
        np = self._np
        tokens = self._tokenizer.encode_batch(texts, add_special_tokens=True)
        inputs = {
            "input_ids": np.asarray([item.ids for item in tokens], dtype=np.int64),
            "attention_mask": np.asarray([item.attention_mask for item in tokens], dtype=np.int64),
            "token_type_ids": np.asarray([item.type_ids for item in tokens], dtype=np.int64),
        }
        hidden, = self._model.run(["last_hidden_state"], {key: inputs[key] for key in self._inputs})
        mask = inputs["attention_mask"][..., None]
        vectors = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if vectors.shape != (len(tokens), 384) or not np.isfinite(vectors).all() or (norms == 0).any():
            raise ValueError("Invalid report embeddings")
        return vectors / norms

    def compare(self, reference: str, candidates: list[str]) -> list[float]:
        normalized = self._encode([reference, *candidates])
        np = self._np
        return np.clip(normalized[1:] @ normalized[0], -1, 1).tolist()

    def vectors(self, texts: list[str]) -> list[list[float]] | None:
        if not texts or not self._lock.acquire(blocking=False):
            return None
        try:
            return self._encode(texts).tolist()
        except Exception as error:
            LOGGER.warning("Local embeddings unavailable (%s)", type(error).__name__)
            return None
        finally:
            self._lock.release()

    def evidence(self, reference: str, candidates: list[str]) -> list[dict | None]:
        if not candidates or not self._lock.acquire(blocking=False):
            return [None] * len(candidates)
        try:
            return [
                {"model_version": MODEL_VERSION, "cosine": score}
                for score in self.compare(reference, candidates)
            ]
        except Exception as error:
            LOGGER.warning("Report embeddings unavailable (%s)", type(error).__name__)
            return [None] * len(candidates)
        finally:
            self._lock.release()


def load_report_embedder(model_path: str) -> ReportEmbedder | None:
    if not model_path:
        return None
    try:
        return ReportEmbedder(Path(model_path))
    except Exception as error:
        LOGGER.warning("Report embedding model could not start (%s)", type(error).__name__)
        return None
