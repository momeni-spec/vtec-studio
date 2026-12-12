# Adding your own analysis or plot

Put two small files in this folder; the program lists the new step after a restart. Nothing else needs editing.

**1. `my_analysis.yaml`** – what the program shows:

```yaml
steps:
  - id: MY_01                     # unique id
    phase: P3_03                  # section it appears in (see vtecstudio/catalog/steps.yaml)
    title: "My analysis"
    what: "One line that explains it."
    kind: science                 # core | characterisation | analysis | validation | science
    depends_on: [P3_03_C1]        # steps whose outputs it reads
    figures:
      - {id: MY_F1, title: "My figure"}
```

**2. `my_analysis.py`** – what it does:

```python
from vtecstudio.registry import implements

@implements("MY_01")
def run(ctx):
    # ctx.recipe   all choices (dates: ctx.recipe.dates(), models, geometries ...)
    # ctx.out_dir  results folder;  ctx.log("text");  ctx.progress(0.5, "half")
    # ctx.wants_figure("MY_F1") -> True if the figure was ticked
    return {"days": len(ctx.recipe.dates())}
```
