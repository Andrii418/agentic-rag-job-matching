<div align="center">

<img src="requisight/page/icon.svg" width="72" alt="">

# Requisight

**Reads a job offer and shows which lines of your public code prove what it asks for.**

[![tests](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml/badge.svg)](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Hugging_Face-FFD21E?logo=huggingface&logoColor=black)
![ONNX](https://img.shields.io/badge/ONNX-005CED?logo=onnx&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Cloudflare](https://img.shields.io/badge/Cloudflare-Workers_AI-F38020?logo=cloudflare&logoColor=white)

</div>

Paste a job offer in Polish or in English and give a GitHub login. Requisight lists what the offer asks for and answers
every point with a file, a line and a link, or says that the code does not show it.

"Experience with REST APIs" leads to an endpoint, "SQL" to a query with a join, and "splitting expenses between people"
to the function that settles debts, even though none of these words has to appear in the code.

The report also says what is worth building and in which repository, gives a text for the application in which every
statement links to a line of code, and lists questions that somebody could ask about that code.

## How it works

```mermaid
flowchart LR
    offer[Job offer] -->|language model| points[Points of the offer]
    account[Public repositories] --> fragments[Fragments of code]
    points --> search[Search by signs and meaning]
    fragments --> search
    search --> agent[Agent]
    agent -->|looks further| search
    agent --> check[Check of the quoted lines]
    check -->|no such line| agent
    check --> report[Report with links]
```

1. **Reading the offer.** A language model lists the requirements, the things that are nice to have and the duties. Each
   point has to quote the offer. A point whose quote is not there is dropped.
2. **Reading the code.** Small repositories are downloaded as one archive, large ones file by file. Forks, installed
   packages, generated files and folders with somebody else's licence are left out, so the answers come from code written
   by the owner of the account. Files are cut into fragments where a function, a class or a block ends.
3. **Looking for signs.** [`skills.toml`](requisight/skills.toml) describes technologies and practices: how offers call
   them in both languages and what they leave behind in code. `Kafka` needs a producer or a consumer, a comment about
   Kafka is not enough, and RabbitMQ does not pass for it. A point that only names technologies is settled here, with
   the difference between "and" and "or". English on level B2 or work in Scrum are marked as things that no code can
   show.
4. **Searching by meaning.** A model trained for this project turns points and fragments into vectors and finds code for
   requirements that no dictionary lists.
5. **Judging.** Every other point goes to an [agent](requisight/agent.py) with the fragments that were found. It can
   search again in other words, look for an exact name in all files or open a file. Then it decides: found, partly or
   missing, and quotes the lines that prove it.
6. **Checking the agent.** The program does not take its word for it. The file has to exist and the quoted code has to be
   in it. A wrong line number is corrected and an import is followed to the line that uses it. Comments and texts of a
   page are refused, and a package that is only listed among dependencies proves a point partly at most. Nothing counts
   as found while a technology named in the point has no trace in the code, and nothing counts as missing before a
   search. A verdict without a confirmed line goes back to the agent.

The page shows what the agent is doing while it works.

## The model

Training has two steps, both in PyTorch.

The first one fine-tunes [granite-embedding-small-english-r2](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2),
a network with 47 million parameters that already knows programming languages. It learns from fragments of openly
licensed code paired with requirements worded the way offers word them, and from functions paired with their
descriptions. The lines that give a technology away, such as imports, are sometimes hidden, so that the network has to
understand what the rest of the code does.

The second one passes this knowledge on to a table of token vectors with learned weights. The table reads the code: it
needs only NumPy and goes through a whole account in seconds on an ordinary processor. The network, exported to ONNX and
stored in 8-bit numbers, reads only the requirement, which is one sentence. Polish requirements go through a small
[glossary](requisight/glossary.toml) of programming words first.

## Running it

```
pip install -e .
python -m requisight
```

The page opens at http://127.0.0.1:8400. On Windows `start.bat` does the same from the environment in `.venv`.

Settings are read from the environment or from `.env`, which can start as a copy of [`.env.example`](.env.example):

| Name | What it does |
| --- | --- |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Access to Workers AI, the free daily allocation is enough. Without them the search answers alone |
| `DATABASE_URL` | PostgreSQL with pgvector. Without it everything stays in memory |
| `GITHUB_TOKEN` | Raises the hourly limit of the GitHub API |
| `LLM_MODEL` | Another Workers AI model that can call functions |
| `DAILY_NEURONS` | How much of the daily allocation may be used |

`POST /api/analyses` takes `login`, `offer` and `language` (`pl` or `en`) and streams the report as lines of JSON. The
description of the interface is at `/api/docs`.

Tests:

```
pip install -e ".[dev]"
pytest
```

The ones that need a database run when `TEST_DATABASE_URL` points at an empty one.

To train the model from the beginning:

```
pip install -e ".[training]"
python -m requisight.download
python -m requisight.training.lessons
python -m requisight.training.teacher
python -m requisight.training.student
python -m requisight.training.question
python -m requisight.training.exam
```

## What it does with data

Only public repositories are read. The offer and fragments of the code go to Cloudflare Workers AI, which does not store
them and does not train models on them. The code and the report are deleted within a day, and without a database they stay
in memory for an hour at most. Requisight describes code, not people. It gives no scores and does not compare accounts.

## Licences

The base model is published by IBM under the Apache License 2.0, the text and the list of changes are in
[`licenses`](licenses). Training uses files under the MIT, Apache, BSD, ISC, Unlicense and CC0 licences from
[github-code](https://huggingface.co/datasets/codeparrot/github-code) and ten open projects listed in
[`download.py`](requisight/download.py). None of this code is part of the repository.
