import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from tokenizers import Tokenizer
from torch import nn
from torch.nn import functional as F

from requisight.paths import BASE_MODEL, BUILD, MODEL
from requisight.training.batches import Lessons, document
from requisight.training.teacher import DOCUMENT, QUESTION, TEACHER, Encoder

VECTORS = BUILD / "vectors"
PAD = 0
DESCRIBED = 50_000
TEMPERATURE = 0.05
DROPPED = 0.15
PORTION = 4_096


class Student(nn.Module):
    def __init__(self, table: torch.Tensor, width: int, out: int) -> None:
        super().__init__()
        centred = table - table[1:].mean(0)
        _, _, right = torch.svd_lowrank(centred, q=width, niter=4)
        start = centred @ right
        start = start / start.norm(dim=1)[1:].mean()
        self.table = nn.Parameter(start)
        self.weight = nn.Parameter(torch.zeros(len(self.table), device=table.device))
        self.lift = nn.Parameter(torch.zeros(out, width, device=table.device))

    def pooled(self, tokens: torch.Tensor) -> torch.Tensor:
        weights = torch.exp(self.weight[tokens].clamp(-6, 6)) * (tokens != PAD)
        summed = F.embedding_bag(tokens, self.table, per_sample_weights=weights, mode="sum")
        return summed / weights.sum(1, keepdim=True).clamp_min(1e-6)

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.pooled(tokens) @ self.lift.T, dim=-1)

    @torch.no_grad()
    def fit_lift(self, tokens: torch.Tensor, target: torch.Tensor) -> None:
        made = torch.cat([self.pooled(part) for part in tokens.split(512)])
        ridge = torch.eye(made.shape[1], device=made.device) * 1e-3 * made.square().sum(1).mean()
        self.lift[:] = torch.linalg.solve(made.T @ made / len(made) + ridge, made.T @ target / len(made)).T


def teach_vectors() -> None:
    VECTORS.mkdir(parents=True, exist_ok=True)
    encoder = Encoder(TEACHER)
    lessons, exam = Lessons(exam=False), Lessons(exam=True)
    codes = [document(row["path"], row["text"]) for row in lessons.fragments]
    codes += [pair["text"] for pair in lessons.described[:DESCRIBED]]
    words = [pair["words"] for pair in lessons.described[:DESCRIBED]]
    asked = sorted({lessons.phrase(key) for key in lessons.keys for _ in range(400)})
    held = [document(row["path"], row["text"]) for row in exam.fragments]
    for name, texts, longest in (
        ("codes", codes, DOCUMENT),
        ("words", words + asked, QUESTION),
        ("held", held, DOCUMENT),
    ):
        began = time.time()
        np.save(VECTORS / f"{name}.npy", encoder.encode(texts, longest, 96).half().cpu().numpy())
        (VECTORS / f"{name}.json").write_text(json.dumps(texts), encoding="utf-8")
        print(name, len(texts), f"{time.time() - began:.0f} s", flush=True)


def load(name: str) -> tuple[list[str], torch.Tensor]:
    texts = json.loads((VECTORS / f"{name}.json").read_text(encoding="utf-8"))
    return texts, torch.from_numpy(np.load(VECTORS / f"{name}.npy")).cuda().float()


def numbered(tokenizer: Tokenizer, texts: list[str]) -> list[np.ndarray]:
    tokenizer.no_padding()
    tokenizer.enable_truncation(DOCUMENT)
    rows = []
    for at in range(0, len(texts), PORTION):
        portion = tokenizer.encode_batch(texts[at : at + PORTION], add_special_tokens=False)
        rows += [np.array(item.ids, dtype=np.int32) for item in portion]
    return rows


def packed(rows: list[np.ndarray], known: np.ndarray) -> torch.Tensor:
    rows = [known[row] for row in rows]
    rows = [row[row > 0] for row in rows]
    table = np.zeros((len(rows), max(map(len, rows))), dtype=np.int32)
    for number, row in enumerate(rows):
        table[number, : len(row)] = row
    return torch.from_numpy(table)


def taken(data: torch.Tensor, chosen: torch.Tensor, dropped: float = 0.0) -> torch.Tensor:
    tokens = data[chosen].cuda().long()
    tokens = tokens[:, : max(1, int((tokens != PAD).sum(1).max()))]
    return tokens.masked_fill(torch.rand(tokens.shape, device="cuda") < dropped, PAD) if dropped else tokens


def ranked_alike(made: torch.Tensor, wanted: torch.Tensor) -> torch.Tensor:
    given, right = F.log_softmax(made / TEMPERATURE, 1), F.log_softmax(wanted / TEMPERATURE, 1)
    return F.kl_div(given, right, log_target=True, reduction="batchmean")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--target", type=Path, default=MODEL)
    options = parser.parse_args()
    torch.manual_seed(5)
    if options.fresh or not (VECTORS / "held.npy").exists():
        teach_vectors()
    began = time.time()
    tokenizer = Tokenizer.from_file(str(BASE_MODEL / "tokenizer.json"))
    codes, code_vectors = load("codes")
    asked, asked_vectors = load("words")
    held, held_vectors = load("held")
    rows = numbered(tokenizer, codes)
    kept = np.flatnonzero(np.bincount(np.concatenate(rows), minlength=tokenizer.get_vocab_size()) >= 3)
    known = np.zeros(tokenizer.get_vocab_size(), dtype=np.int32)
    known[kept] = np.arange(1, len(kept) + 1)
    code, held_code = packed(rows, known), packed(numbered(tokenizer, held), known)
    print(len(kept), "tokens kept", tuple(code.shape), f"{time.time() - began:.0f} s", flush=True)
    base = Encoder(TEACHER).model.get_input_embeddings().weight.detach().float()
    table = torch.cat([base.new_zeros(1, base.shape[1]), base[torch.from_numpy(kept).cuda()]])
    student = Student(table, options.width, code_vectors.shape[1])
    some = torch.randperm(len(code))[:20_000]
    student.fit_lift(taken(code, some), code_vectors[some.cuda()])
    optimizer = torch.optim.Adam([{"params": [student.table, student.weight]}, {"params": [student.lift]}])
    size, matched, phrases, others = 512, 128, 256, 1024
    fragments, each = len(code) - DESCRIBED, len(code) // (size - matched)
    steps = options.epochs * each
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, [5e-3, 1e-3], total_steps=steps, pct_start=0.1)
    total = 0.0
    for number in range(1, steps + 1):
        described = torch.randint(DESCRIBED, (matched,))
        chosen = torch.cat([fragments + described, torch.randint(len(code), (size - matched,))])
        spoken = [described, torch.randint(DESCRIBED, len(asked), (phrases,)), torch.randint(len(asked), (others,))]
        target = code_vectors[chosen.cuda()]
        made = student(taken(code, chosen, DROPPED))
        anchors = torch.cat([asked_vectors[torch.cat(spoken).cuda()], target])
        loss = ranked_alike(anchors @ made.T, anchors @ target.T) + 1 - (made * target).sum(1).mean()
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        schedule.step()
        total += loss.item()
        if number % each == 0:
            with torch.inference_mode():
                parts = torch.arange(len(held_code)).split(512)
                near = torch.cat([student(taken(held_code, part)) for part in parts])
                close = (near * held_vectors).sum(1).mean().item()
            print(f"{number // each} loss {total / each:.3f} close {close:.3f} {time.time() - began:.0f} s", flush=True)
            total = 0.0
    export(student, kept, tokenizer, options.target)


def export(student: Student, kept: np.ndarray, tokenizer: Tokenizer, folder: Path) -> None:
    folder.mkdir(exist_ok=True)
    table = student.table.detach().cpu().numpy()
    size = np.abs(table).max(axis=1, keepdims=True).clip(1e-6)
    np.savez_compressed(
        folder / "reader.npz",
        table=np.round(table / size * 127).astype(np.int8),
        scale=(size[:, 0] / 127).astype(np.float32),
        weight=student.weight.detach().clamp(-6, 6).exp().cpu().numpy().astype(np.float32),
        lift=student.lift.detach().cpu().numpy().astype(np.float32),
        kept=kept.astype(np.int32),
    )
    tokenizer.no_truncation()
    tokenizer.save(str(folder / "tokenizer.json"), pretty=False)
    print({file.name: round(file.stat().st_size / 1e6, 1) for file in folder.iterdir()})


if __name__ == "__main__":
    main()
