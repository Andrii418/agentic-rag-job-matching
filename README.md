<div align="center">

<img src="requisight/page/icon.svg" width="84" alt="">

# Requisight

**The offer asks. Your code answers.**

Paste a job offer, type a GitHub login and see which lines of public code meet each requirement.

[![tests](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml/badge.svg)](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Hugging_Face-FFD21E?logo=huggingface&logoColor=black)
![ONNX](https://img.shields.io/badge/ONNX-005CED?logo=onnx&logoColor=white)<br>
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Cloudflare](https://img.shields.io/badge/Cloudflare-Workers_AI-F38020?logo=cloudflare&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?logo=vercel&logoColor=white)

### [Open the website](https://requisight.vercel.app)

[What you get](#what-you-get) · [How it works](#how-it-works) · [The agent](#the-agent) · [The model](#the-model) · [Run it locally](#run-it-locally) · [API](#api)

<a href="https://requisight.vercel.app"><img src="docs/demo.gif" alt="A sentence of a job offer is joined by a line with the code that proves it. Then the application text, the interview questions and a whole analysis follow."></a>

<sub>The example from the website: an analysis of the author's own account, recorded and played back faster than it ran.</sub>

</div>

An offer asks for SQL, Docker or experience with REST APIs. The answer is often on GitHub already, somewhere in one of
many repositories. Requisight finds it: it splits the offer into requirements, reads the public code of one account and
ties every requirement to a file, a line and a link.

It looks for meaning, not only for words. "Experience with REST APIs" leads to an endpoint, "SQL" to a query with a join
and "splitting expenses between people" to the function that settles debts, even though none of these words has to
appear in the code. When the code shows nothing, the page says so and suggests what to build.

It is a tool for people who look for a job. It describes code, not people, so there are no scores and no comparisons.

## What you get

<table>
<tr>
<td width="50%" valign="top">

![A requirement about language models that call tools, answered with line 141 of agent.py](docs/proof.png)

**A line for every requirement.** The answer, a short reason and up to three places in the code. The links lead to the
commit that was read, so they stay right when the code changes later.

</td>
<td width="50%" valign="top">

![Sentences of an application text, each marked as confirmed in the code](docs/letter.png)

**A text for the application.** Every sentence is tied to a line of code and can be copied together with the links. It is
a draft to be put in one's own words.

</td>
</tr>
<tr>
<td width="50%" valign="top">

![Four questions about decisions made in the code](docs/questions.png)

**Interview questions.** What somebody who opens the same code could ask about. Each question stands next to the lines it
concerns.

</td>
<td width="50%" valign="top">

![A requirement that is not in the code, with what was checked and what could be built](docs/missing.png)

**What is missing.** What the program looked for, and a small thing worth building in a repository where it would make
sense.

</td>
</tr>
</table>

Each requirement gets one of six answers:

| Answer | Meaning |
| --- | --- |
| **Found** | The code does what the point asks for |
| **Partly** | The code does some of it, for example there is Docker but no Kubernetes |
| **Missing** | The code does not do it, and the page lists what was checked |
| **To check** | There is no certain proof, so the page shows the code that is closest in meaning |
| **Seen on the account** | The repositories show it by themselves, like the use of Git |
| **Beyond code** | No code can show it, like a level of English or work in Scrum |

The page is in Polish and in English, works on a phone and with a keyboard, needs no account, sets no cookies and loads
nothing from other servers. It is written in plain HTML, CSS and JavaScript modules, without a framework and without a
build step.

![The form, a requirement with its code, the application text and the interview questions on a phone](docs/phone.png)

## How it works

![The offer becomes requirements and the account becomes fragments of code. The search joins them, the agent judges, the program checks the quoted lines and the report shows them.](docs/flow.svg)

1. **The offer becomes requirements.** A language model lists what is required, what is nice to have and what the duties
   are. Every point has to quote the offer, and a point whose quote is not there is dropped.
2. **The account becomes fragments.** Forks, installed packages, generated files and folders with somebody else's licence
   are left out, so the answers come from the owner's own projects. Files are cut where a function, a class or a block
   ends, and each fragment keeps its line numbers and its commit.
3. **Three searches work together.** Vectors compare the meaning, words count more the rarer they are, and a
   [dictionary](requisight/skills.toml) of more than 130 technologies and practices knows what each of them leaves behind
   in code. For Kafka it is a producer, a consumer or an image in the settings. A comment about Kafka is not enough.
4. **An agent judges the rest.** A point that only names technologies is settled by their traces, with the difference
   between "and" and "or". Every other point goes to an agent, which reads the fragments, looks further and decides.
5. **The program checks the agent.** It opens the file and looks for the quoted line. When no quoted line can be
   confirmed, the verdict goes back to the agent.
6. **The summary stands on confirmed lines only.** They are the source of the application text and the questions. A
   sentence that names another project than the one its line comes from is corrected or left out.

The offer and the account are read at the same time, up to eight requirements are judged side by side, and every event is
streamed. The page marks a sentence as soon as its answer is ready and shows what the agent searches for and opens.

## The agent

Each agent has one requirement, the fragments found for it and four [tools](requisight/agent.py):

| Tool | What it does |
| --- | --- |
| `search_code` | Finds fragments of code by a description of what they do |
| `find_text` | Lists the lines with an exact text in all repositories |
| `open_file` | Shows more lines of one file |
| `decide` | Gives the verdict, a short reason and up to three quoted lines, and ends the work |

A language model can be wrong and still sound certain, so its answer counts only after the
[check](requisight/evidence.py):

- The file has to exist and the quoted code has to be in it. A wrong line number is moved to the nearest place with that
  code.
- Comments and texts of a page prove nothing. An import leads to the line that uses it, and a package that is only listed
  among dependencies proves a point partly at most.
- A point does not count as found while a technology it requires has no trace in the code. RabbitMQ does not pass for
  Kafka.
- An agent that calls something missing without looking for it is sent back to search in other words.
- There are two rounds of looking with up to three calls each, and the same question is not answered twice. After that
  the agent has to decide.

The agent is told to treat the offer and the code as data. Whatever is written in them, a point is found only with a line
that exists. When the language model does not answer or its free daily allocation runs out, the search finishes the
report alone and the page says so.

## The model

![The network is fine-tuned on requirements and descriptions paired with code, then split into a reader of the requirement and a reader of the code that share one space](docs/model.svg)

The search by meaning uses a model trained for this project. It starts from
[granite-embedding-small-english-r2](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2), a small open
network by IBM that already knows programming languages. In PyTorch it learns from more than 100,000 fragments of openly
licensed code: a requirement, worded the way offers word it, has to find the fragments that meet it among all the others,
and a description has to find its function. The lines that give a technology away, such as imports, are sometimes hidden,
so the network has to understand what the rest of the code does.

After the training there are two readers, and their vectors of 384 numbers lie in one space:

| File | Reads | What it is |
| --- | --- | --- |
| `question.onnx` | The requirement, which is one sentence | The network itself in 8-bit numbers, run with ONNX Runtime |
| `reader.npz` | All the code of the account | A table of token vectors with learned weights, taught by the network and run with NumPy |

Both work on an ordinary processor. Polish requirements go through a small [glossary](requisight/glossary.toml) of
programming words first, because the network knows English.

## Built with

| Part | Tools |
| --- | --- |
| Server | Python, FastAPI, Pydantic, HTTPX, asyncio |
| Language model | Gemma 4 on Cloudflare Workers AI, with tools described by Pydantic models |
| Trained model | PyTorch, Hugging Face Transformers and Tokenizers, ONNX Runtime, NumPy |
| Database | PostgreSQL with pgvector, Psycopg |
| Page | HTML, CSS, JavaScript modules, Pygments for the colours of the code |
| Quality | pytest, Ruff, GitHub Actions with a real PostgreSQL |
| Hosting | Vercel and Neon |

### Project structure

```text
requisight/
├── app.py, visitor.py           the HTTP interface and daily limits without accounts
├── analysis.py                  the course of one analysis, from the offer to the report
├── offer.py, paper.py           turn the offer into requirements and find their place in the text
├── github.py, code.py           turn public repositories into fragments with line numbers
├── skills.py, skills.toml       technologies, their names in offers and their traces in code
├── translate.py, glossary.toml  Polish programming words in English
├── search.py, reader.py         search by meaning, by words and by traces, the trained model
├── agent.py, evidence.py        the agent, its tools and the check of every quoted line
├── advice.py                    what to build, the application text and the questions
├── llm.py                       the language model and the count of the free allocation
├── store.py, schema.sql         PostgreSQL with pgvector, or memory
├── page/, ink.py                the page in Polish and in English, colours of the code
├── example/, example.py         the offers and the recording of the example on the page
├── model/                       files of the trained model
├── training/, download.py       lessons, fine-tuning, the table, the export and the data
└── settings.py, paths.py        settings from the environment, places of the files
tests/                           tests of every part
```

## Run it locally

Python 3.12 or newer is enough to start. Without any keys the program works with the search alone, without the agent and
the summary.

```
git clone https://github.com/Andrii418/agentic-rag-job-matching.git
cd agentic-rag-job-matching
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m requisight
```

On Linux and macOS the fourth line is `source .venv/bin/activate`. The page is at http://127.0.0.1:8400. On Windows
`start.bat` starts the program again and opens the page.

### Settings

They are read from the environment or from a file named `.env`, which can start as a copy of
[`.env.example`](.env.example):

| Name | What it does |
| --- | --- |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Access to Workers AI. The free daily allocation is enough |
| `DATABASE_URL` | PostgreSQL with pgvector. Without it everything stays in memory |
| `GITHUB_TOKEN` | Raises the hourly limit of the GitHub API. A token that has expired is left out |
| `LLM_MODEL` | Another Workers AI model that can call functions |
| `DAILY_NEURONS` | How much of the daily allocation may be used |
| `OFFERS_A_DAY` | How many offers a day one visitor may check with the language model, 3 by default |
| `BLOCKED_LOGINS` | Accounts whose owners do not want to be checked, separated with commas |
| `CRON_SECRET` | The password of the address that deletes old code, needed only on a server |

### Tests

```
pip install -e ".[dev]"
pytest
```

GitHub and the language model are replaced with prepared answers, so no network and no keys are needed. The tests of the
database run when `TEST_DATABASE_URL` points at an empty PostgreSQL with pgvector.

### Training

The trained model is already in the repository. To make it again from the beginning, on a graphics card with CUDA:

```
pip install -e ".[training]"
python -m requisight.download
python -m requisight.training.lessons
python -m requisight.training.teacher
python -m requisight.training.student
python -m requisight.training.question
```

These commands download the base network and openly licensed code, pair requirements with code, fine-tune the network,
teach the table and export the network to ONNX.

### Deployment

[requisight.vercel.app](https://requisight.vercel.app) runs on Vercel with a database at [Neon](https://neon.com).

1. Create a PostgreSQL database. The program makes the tables and turns pgvector on by itself.
2. Import the repository to Vercel as it is. The entry point is in [`pyproject.toml`](pyproject.toml), and the region, the
   time limit, the security headers and the daily jobs are in [`vercel.json`](vercel.json).
3. Add the settings from the table as environment variables. `DATABASE_URL` is needed there, because copies of the program
   do not share their memory. `CRON_SECRET`, a random text of at least 16 characters, lets the jobs delete old code also
   when nobody visits the page.

## API

The page uses one address, `POST /api/analyses`, and other programs can use it too:

```python
import json

import httpx

order = {
    "login": "octocat",
    "offer": "We expect practice in SQL and FastAPI. Nice to have: Docker.",
    "language": "en",
    "allowed": True,
}
with httpx.stream("POST", "http://127.0.0.1:8400/api/analyses", json=order, timeout=None) as answer:
    for line in answer.iter_lines():
        print(json.loads(line))
```

`language` is `pl` or `en`. `allowed` has to be true and means that the account belongs to the person who asks or that its
owner has agreed. The answer is a stream of JSON lines:

| Event | What it carries |
| --- | --- |
| `offer` | The text of the offer line by line and the list of requirements |
| `account` | The login and what was read |
| `step` | What the agent searches for, looks up or opens |
| `verdict` | The answer to one requirement with the reason and the proofs: repository, file, line, code and link |
| `advice` | What to build, the application text and the questions |
| `note` | The language model is not available and the search goes on alone |
| `problem` | Why there is no report, for example an unknown account |
| `done` | The end of the report |

On the website one visitor can run 20 analyses a day, the first three with the language model. The full description of
the interface is at `/api/docs`.

## Data and consent

- Requisight is made for checking your own code. The form asks for a confirmation that the account belongs to the visitor
  or that its owner has agreed. It is not meant for choosing candidates.
- An owner who does not want to be checked can have the account blocked by writing in the
  [issues](https://github.com/Andrii418/agentic-rag-job-matching/issues).
- Only public repositories are read, and only when somebody asks.
- The offer and fragments of the code go to Cloudflare Workers AI, which does not store them and does not train models on
  them.
- The website keeps the code and the report in a Neon database and deletes them within a day. Without a database they stay
  in memory only.
- Daily limits need no account. The address of a visitor becomes a keyed hash, which is deleted the next day.

## Licences

The base network is published by IBM under the Apache License 2.0. Its text and the list of changes are in
[`licenses`](licenses). The training uses files under the MIT, Apache, BSD, ISC, Unlicense and CC0 licences from
[github-code](https://huggingface.co/datasets/codeparrot/github-code) and ten open projects listed in
[`download.py`](requisight/download.py). None of this code is part of the repository.
