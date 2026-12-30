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

### [Open the website](https://requisight.vercel.app)

</div>

![A job offer on the left, a line of code that proves one of its points on the right](docs/laptop.png)

Paste a job offer in Polish or in English and give a GitHub login. Requisight lists what the offer asks for and answers
every point with a file, a line and a link, or says that the code does not show it. Nobody has to sign in.

"Experience with REST APIs" leads to an endpoint, "SQL" to a query with a join, and "splitting expenses between people"
to the function that settles debts, even though none of these words has to appear in the code.

The report also says what is worth building and in which repository, gives a text for the application in which every
statement links to a line of code, and lists questions that somebody could ask about that code.

## The page

The offer lies on the left like a printed sheet and the code is on a screen on the right. Points proved by the code are
marked in green, points proved partly in yellow, missing ones in red and those that no code can show in grey. A thread
joins the chosen sentence with the line that answers it. While the agent works, the marks fill in one after another and
the screen shows what it searches for and which files it opens.

<p align="center">
  <img src="docs/marks.png" width="49%" alt="A whole offer with found, partly proved and missing points in different colours">
  <img src="docs/text.png" width="49%" alt="A text for the application in which every sentence leads to a line of code">
</p>

On a phone the code opens right under the chosen sentence:

![The start page, a sentence with its code, ideas what to build and interview questions on a phone](docs/phone.png)

The page opens with the recording of a real analysis, in Polish and in English. It is written in plain HTML, CSS and
JavaScript modules, works on a phone and with a keyboard, sets no cookies and loads nothing from other servers.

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
    check --> summary[Summary]
    summary --> report[Report with links]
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
7. **Writing the summary.** The model proposes what to build and in which repository, a text for the application and
   questions about the code. Every sentence of that text has to point at a line confirmed before. When it names another
   project than the one the line comes from, it is corrected or left out.

Links lead to the commit that was read, so they stay right when the code changes later.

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
| `GITHUB_TOKEN` | Raises the hourly limit of the GitHub API. A token that has expired is left out |
| `LLM_MODEL` | Another Workers AI model that can call functions |
| `DAILY_NEURONS` | How much of the daily allocation may be used. When it runs out, the search answers alone |
| `OFFERS_A_DAY` | How many offers a day one visitor may check with the language model, 3 by default. Later ones get the search alone |
| `BLOCKED_LOGINS` | Accounts whose owners do not want to be checked, separated with commas |
| `CRON_SECRET` | The password of the address that deletes old code, needed only on a server |

`POST /api/analyses` takes `login`, `offer`, `language` (`pl` or `en`) and `allowed`, which has to be `true` and means
that the account belongs to the person who asks or that its owner has agreed. The report is streamed as lines of JSON.
The description of the interface is at `/api/docs`.

The example on the page is recorded with the offers from [`requisight/example`](requisight/example):

```
python -m requisight.example <login>
```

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

## Running it on Vercel

[requisight.vercel.app](https://requisight.vercel.app) runs there with a database at [Neon](https://neon.com). The
repository can be imported as it is. The entry point is in [`pyproject.toml`](pyproject.toml), and the region, the time
limit, the security headers and the daily jobs are in [`vercel.json`](vercel.json). The settings from the table go to
the environment variables of the project. `DATABASE_URL` is needed there, because copies of the program do not share
their memory. `CRON_SECRET`, a random text of at least 16 characters, lets the jobs delete old code four times a day, also
when nobody visits the page.

## Data and consent

Requisight is made for people who look for a job and check their own code. The form asks for a confirmation that the
account belongs to the visitor or that its owner has agreed, and an owner who does not want to be checked can have the
account blocked. The program describes code, not people. It gives no scores, compares nobody and is not meant for
choosing candidates.

Only public repositories are read, and only when somebody asks. The offer and fragments of the code go to Cloudflare
Workers AI, which does not store them and does not train models on them. The page runs on Vercel and keeps the code and
the report in a Neon database, from which they are deleted within a day. Without a database they are kept in memory
only. Daily limits need no account: the address of a visitor becomes a keyed hash, which is deleted the next day.

## Licences

The base model is published by IBM under the Apache License 2.0, the text and the list of changes are in
[`licenses`](licenses). Training uses files under the MIT, Apache, BSD, ISC, Unlicense and CC0 licences from
[github-code](https://huggingface.co/datasets/codeparrot/github-code) and ten open projects listed in
[`download.py`](requisight/download.py). None of this code is part of the repository.
