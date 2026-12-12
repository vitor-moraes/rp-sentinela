# ACidade ON Ribeirão Preto (local news)

## What it is

ACidade ON is a regional news outlet with a dedicated Ribeirão Preto section. It covers what citizens care about day to day: health, water supply, traffic, public works and city spending. It publishes an **RSS feed with the full article text**: <https://www.acidadeon.com/ribeiraopreto/feed/>.

## How the base is built

`make ingest-news` reads the feed and stores each new article once, keyed by its feed `guid`. Each article keeps its title, URL, publication time, categories and cleaned text. CPF numbers in the text are masked; CNPJs are kept. Articles are not labeled with topics yet, and only the latest stories in the feed are available.

## What it contains

Each feed item has:

- a title, date and link;
- categories and tags, e.g. `Cotidiano`, `Política`, `saerp`, `falta de água`;
- the full article body (HTML).

Typical stories could be:

- the city opening a tender, which can also appear in the gazette (see the [sources overview](README.md));
- water outages in some neighborhoods;
- changes to traffic, public transport or cycle lanes.
