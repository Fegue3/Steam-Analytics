# Branch de dados

Esta branch órfã contém apenas os dados brutos e os logs gerados
automaticamente pelos GitHub Actions durante a recolha do projeto
Steam Analytics.

## Estrutura

```text
raw/
├── players/AAAA-MM-DD.jsonl
├── store/AAAA-MM-DD.jsonl
├── metadata/AAAA-MM-DD.jsonl
└── steamspy/AAAA-MM-DD.jsonl

logs/
├── players/AAAA-MM-DD.log
├── store/AAAA-MM-DD.log
└── daily/AAAA-MM-DD.log
```

Os ficheiros JSONL contêm uma linha JSON por execução de cada coletor.
O formato e o significado dos campos estão documentados em
`docs/recolha.md` na branch `main`.

Esta branch é gerida pelos GitHub Actions e não deve ser editada
manualmente.

## Uso dos dados

Os dados foram recolhidos para um projeto académico da UBI e estão
publicados para que o estudo possa ser replicado com os mesmos dados.
Destinam-se a uso académico e não têm licença própria: vêm de fontes
públicas (Steam Web API, loja Steam e SteamSpy), cujas regras continuam
a aplicar-se, como os
[termos da Steam Web API](https://steamcommunity.com/dev/apiterms).

- **Sem dados pessoais:** só valores agregados por jogo (jogadores em
  simultâneo, preços, avaliações).
- **Estimativas:** os proprietários em `raw/steamspy/` são estimativas
  do SteamSpy, dadas como intervalo, e não valores oficiais da Steam.
- **Citação:** quem usar os dados deve indicar o repositório
  [Steam-Analytics](https://github.com/Fegue3/Steam-Analytics) como fonte.
