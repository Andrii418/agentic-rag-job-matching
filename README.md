<div align="center">

<img src="requisight/page/icon.svg" width="72" alt="">

# Requisight

**Takes the requirements of a job offer and shows the lines of your public code that prove them.**

[![tests](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml/badge.svg)](https://github.com/Andrii418/agentic-rag-job-matching/actions/workflows/tests.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Hugging_Face-FFD21E?logo=huggingface&logoColor=black)
![NumPy](https://img.shields.io/badge/NumPy-013243?logo=numpy&logoColor=white)
![ONNX](https://img.shields.io/badge/ONNX-005CED?logo=onnx&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)

</div>

Give Requisight a GitHub login and a list of requirements, in Polish or in English. It reads the public repositories of
that account and answers every requirement with a file, a line and a link, or says that it found nothing.

"Experience with REST APIs" leads to an endpoint, "SQL" to a query with a join, and "splitting expenses between people"
to the function that settles debts, even though none of these words has to appear in the code.

## How it works

1. **Reading the code.** Small repositories are downloaded as one archive, large ones file by file. Forks, installed
   packages, generated files and folders with somebody else's licence are left out, so the answers come from code written
   by the owner of the account.
2. **Dividing it into fragments.** Files are cut where a function, a class or a block ends, in any language.
3. **Looking for signs.** [`skills.toml`](requisight/skills.toml) describes technologies and practices: how offers call
   them in both languages and what they leave behind in code. `Kafka` needs a producer or a consumer, a comment about
   Kafka is not enough. English on level B2 or work in Scrum are marked as things that no code can show.
4. **Searching by meaning.** A model trained for this project turns requirements and fragments into vectors. It puts the
   most convincing fragment first and finds code for requirements that no dictionary lists. Requirements in Polish go
   through a small [glossary](requisight/glossary.toml) of programming words first.
5. **Pointing at the line.** The line is the strongest sign in the fragment or, without one, the line closest in meaning
   to the requirement. Only a sign counts as a proof. Code that is merely similar in meaning is shown as a place to
   check.

## The model

Training has two steps, both in PyTorch.

The first one fine-tunes [granite-embedding-small-english-r2](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2),
a network with 47 million parameters that already knows programming languages. It learns from fragments of openly
licensed code paired with requirements worded the way offers word them, and from functions paired with their
descriptions. The lines that give a technology away, such as imports, are sometimes hidden, so that the network has to
understand what the rest of the code does.

The second one passes this knowledge on to a table of token vectors with learned weights. The table reads the code: it
needs only NumPy and goes through a whole account in seconds on an ordinary processor. The network, exported to ONNX and
stored in 8-bit numbers, reads only the requirement, which is one sentence.

## Running it

```
pip install -e .
python -m requisight
```

The page opens at http://127.0.0.1:8400. On Windows `start.bat` does the same. GitHub allows a limited number of
requests per hour without signing in, a token in `GITHUB_TOKEN` raises the limit.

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

Only public repositories are read, and nothing is written to disk: the code of an account stays in memory for an hour at
most. Requisight describes code, not people. It gives no scores and does not compare accounts.

## Licences

The base model is published by IBM under the Apache License 2.0, the text and the list of changes are in
[`licenses`](licenses). Training uses files under the MIT, Apache, BSD, ISC, Unlicense and CC0 licences from
[github-code](https://huggingface.co/datasets/codeparrot/github-code) and ten open projects listed in
[`download.py`](requisight/download.py). None of this code is part of the repository.
