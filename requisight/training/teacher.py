import argparse
import math
import time
from pathlib import Path

import torch
from torch.nn import functional as F
from transformers import AutoModel, AutoTokenizer

from requisight.paths import BASE_MODEL, BUILD
from requisight.training.batches import Batch, Lessons
from requisight.training.exam import by_vectors, examine

TEACHER = BUILD / "teacher"
QUESTION, DOCUMENT = 48, 288
CHUNK = 24


class Encoder:
    def __init__(self, folder=BASE_MODEL, train: bool = False) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        self.model = AutoModel.from_pretrained(folder, attn_implementation="sdpa").to("cuda")
        self.model.train(train)

    def tokens(self, texts: list[str], longest: int) -> dict[str, torch.Tensor]:
        packed = self.tokenizer(texts, truncation=True, max_length=longest, padding=True, return_tensors="pt")
        return {name: packed[name].to("cuda") for name in ("input_ids", "attention_mask")}

    def forward(self, texts: list[str], longest: int) -> torch.Tensor:
        with torch.autocast("cuda", dtype=torch.bfloat16):
            hidden = self.model(**self.tokens(texts, longest)).last_hidden_state[:, 0]
        return F.normalize(hidden.float(), dim=-1)

    @torch.inference_mode()
    def encode(self, texts: list[str], longest: int = DOCUMENT, size: int = 64) -> torch.Tensor:
        order = sorted(range(len(texts)), key=lambda number: len(texts[number]))
        parts = [self.forward([texts[n] for n in order[at : at + size]], longest) for at in range(0, len(order), size)]
        vectors = torch.cat(parts)
        result = torch.empty_like(vectors)
        result[torch.tensor(order, device=vectors.device)] = vectors
        return result


def loss_of(questions: torch.Tensor, documents: torch.Tensor, batch: Batch, temperature: float) -> torch.Tensor:
    positive = torch.from_numpy(batch.positive).to(questions.device)
    allowed = torch.from_numpy(batch.allowed).to(questions.device) | positive
    scores = (questions @ documents.T / temperature).masked_fill(~allowed, -math.inf)
    forward = F.log_softmax(scores, dim=1).masked_fill(~positive, 0).sum(1) / positive.sum(1)
    single = positive.sum(0) == 1
    backward = F.log_softmax(scores[:, single], dim=0).masked_fill(~positive[:, single], 0).sum(0)
    return -forward.mean() - 0.5 * backward.mean()


def step(encoder: Encoder, batch: Batch, temperature: float) -> float:
    texts = [(batch.questions, QUESTION), (batch.documents, DOCUMENT)]
    pieces, order = [], []
    for side, (items, longest) in enumerate(texts):
        ranked = sorted(range(len(items)), key=lambda number: len(items[number]))
        for at in range(0, len(ranked), CHUNK):
            numbers = ranked[at : at + CHUNK]
            pieces.append(([items[n] for n in numbers], longest))
            order.append((side, numbers))
    with torch.no_grad():
        vectors = [encoder.forward(*piece) for piece in pieces]
    sides = [torch.empty(len(items), vectors[0].shape[1], device="cuda") for items, _ in texts]
    for (side, numbers), part in zip(order, vectors, strict=True):
        sides[side][numbers] = part
    for side in sides:
        side.requires_grad_()
    loss = loss_of(sides[0], sides[1], batch, temperature)
    loss.backward()
    for (side, numbers), piece in zip(order, pieces, strict=True):
        (encoder.forward(*piece) * sides[side].grad[numbers]).sum().backward()
    return loss.item()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=900)
    parser.add_argument("--rate", type=float, default=4e-5)
    parser.add_argument("--temperature", type=float, default=0.05)
    parser.add_argument("--start", type=Path, default=BASE_MODEL)
    parser.add_argument("--seed", type=int, default=5)
    options = parser.parse_args()
    torch.manual_seed(options.seed)
    lessons, exam = Lessons(exam=False, seed=options.seed), Lessons(exam=True)
    print(f"{len(lessons.fragments)} fragments, {len(lessons.described)} described, {len(lessons.keys)} skills")
    encoder = Encoder(options.start, train=True)
    compare = by_vectors(lambda texts: encoder.encode(texts).cpu().numpy())
    print("before", examine(compare, exam), flush=True)
    optimizer = torch.optim.AdamW(encoder.model.parameters(), lr=options.rate, weight_decay=0.01, fused=True)
    warm = options.steps // 10
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda at: min((at + 1) / warm, max(0.03, (options.steps - at) / (options.steps - warm)))
    )
    began, total = time.time(), 0.0
    for number in range(1, options.steps + 1):
        total += step(encoder, lessons.batch(asked=36, described=28, extra=24), options.temperature)
        torch.nn.utils.clip_grad_norm_(encoder.model.parameters(), 1.0)
        optimizer.step()
        schedule.step()
        optimizer.zero_grad(set_to_none=True)
        if number % 50 == 0:
            print(f"{number} loss {total / 50:.3f} {(time.time() - began) / number:.2f} s per step", flush=True)
            total = 0.0
        if number % 300 == 0:
            print("exam", examine(compare, exam), flush=True)
    encoder.model.save_pretrained(TEACHER)
    encoder.tokenizer.save_pretrained(TEACHER)


if __name__ == "__main__":
    main()
