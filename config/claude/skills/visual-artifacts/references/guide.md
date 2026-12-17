# Guide: a direct explanation, fully open

Sean asked for a guide, a walkthrough or a report, so the page only tells. It
holds no question, prediction, gate, lock, drill, rubric or collapsed block. He
reads from the top to the bottom. For
drills and review, use a Learn page (`references/learn.md`).

Start from `templates/guide.src.html`: a small, working guide with every part
below. Copy it, then replace the content.

## Shell

Declare `<meta name="va:format" content="guide">`. Use the docs shell: a top bar
with no controls, `.docs`, `.docs-side`, and `.docs-main` with one `.doc-page` per
section. `Kit.docs()` builds the sidebar and, under the current link, the outline
of that section. Each section needs an `id`, `data-group` and `data-title`, and the title
is what the sidebar shows, so name the real stage ("Implementation tools").

## Sections

1. **Map and answer.** `.doc-head`, a lede that states the answer, then the map or
   the worked example. No ladder card.
2. **One section per part of the map, in the map's order.** Each has a one-line
   `.takeaway`, one representation from SKILL.md section 2a, then at most three
   short paragraphs. When the page covers a pipeline, the sections follow its
   stages, and each stage opens with `Kit.stageMap`.
3. **Limits and anti-patterns** as statements, when they apply.
4. **Notes and sources.** Numbered, and cited inline as [1].

Write statements. "The determinant is 0 when two columns match" is right; "Why
is the determinant 0 here?" is not (`format-rhetorical`).

## Math

A solution reads like the paper he hands in. Each problem is one `.worked` block: the
statement, the lines he writes (`.work`), the answer box, then the notes. The work holds
none of your words. What you want to tell him goes in the notes, after the answer.

```html
<div class="worked">
  <div class="statement"><b>Problem</b><p>Find the eigenvalues of <span class="tex">A=\begin{bmatrix}2&1\\1&2\end{bmatrix}</span>.</p></div>
  <div class="work">
    <div class="tex display">\det(A-\lambda I)=(2-\lambda)^2-1=(\lambda-1)(\lambda-3)</div>
    <div class="tex display">\therefore\ \lambda=1,\ 3</div>
  </div>
  <div class="answer"><span class="tex display">\lambda=1,\ 3</span></div>
  <div class="notes"><b>Notes</b>
    <p><b class="idea">L3.</b> <span class="tex">A-\lambda I</span> sends a direction to zero, so its determinant is 0.</p>
    <p><b class="trap">Trap.</b> The eigenvalues add up to the trace, which is 4. A sign slip in the determinant shows here.</p>
  </div>
</div>
```

- **The work is what he writes.** A line is a display formula (`.tex.display`). Write it the way
  a grader reads it: `\therefore`, `\Rightarrow`, "s.t.", `\sim` for "row-reduces to", and short
  words inside `\text{}`. No sentence of yours sits between two lines (`worked-prose`, an error).
- **Parts, and true or false.** `p.part` names a part of the work ("Singular values"). For a
  true-or-false item, `p.tf` holds the statement, and the line under it starts with
  `\textbf{T}` or `\textbf{F}` and gives the reason in one line.
- **Every problem ends with `.answer`, then `.notes`** (`worked-no-answer`, `worked-no-notes`
  and `worked-order` are errors). A problem with nothing to compute is a `.worked` block with
  text only.
- **A note starts with a label.** `b.idea` names the idea that a line uses, or the part it is
  about ("(b) Pairs."). `b.trap` marks a trap and says so in words ("Trap."), because colour
  alone must not carry it. A note is one or two sentences. It says which entry drives an
  expansion, why a step is allowed, and a cross-check when one is cheap ("Check.").
- **List the ideas once.** When problems share ideas, open the page with `div.notes.ideas`: one
  paragraph for each idea, and a short code at the start of its label ("L3 Find the
  eigenvalues." for lecture 3). A note cites the code. `idea-unknown` warns when a note cites a
  code that the list does not hold. The same block names the symbols of the work (∴, ∵, s.t.).
- **Say how to read the page** in the lede of a problem set: the lines are what to write, the
  violet block says which idea a line uses, and an orange label is a trap.
- **Not row by row.** Write a row operation as one line of working, `R_2 + 3R_1 = (…)`.
  Group the operations that belong together in one `aligned` block. Redraw the matrix
  only at a checkpoint, such as after a column is cleared (`math-redraw` warns on three
  displays in a row that repeat most of one matrix).
- A set of problems ends with a summary table: problem, answer, key move.
- **Shorthand.** Give the page its macros before `Kit.init()`:
  `Kit.macros({ '\\T': '^{\\mathsf T}', '\\so': '\\therefore\\ ', '\\st': '\\ \\text{s.t.}\\ ', '\\vect': '\\begin{bmatrix}#1\\end{bmatrix}' })`.
- **Long lines.** Break a long line at an equals sign, so that the next line starts with `=`, as on
  paper (`math-clipped` warns at laptop widths). On a phone, a long line scrolls in its own box. An
  answer of several parts is several inline formulas in `.answer`, which wrap between the parts
  (`math-clipped` warns on an answer box at phone widths).
- Never use side columns, number circles, a stepper, a Next button, `details`
  or "Try first". Verify every result by computing it before publishing.
- The older `.latex` block, with "Step N:" labels and words between the lines, is retired
  (`math-old-style` warns). Its words become notes.

## Code

Use `Kit.trace` for an algorithm or data structure. Show the full code once. Run one
concrete example through it and give one step per executed line, so Play lights each
line as it runs. The right side shows the example's own data: the same names and
values as the code, its locals, and its array, table or tree. Compute each state in
the page by running the logic. Give each operation an `op`, so he can jump to it. A
call may run as one step on the calling line, so the walk stays followable.

## Pipelines

When sections or cards walk through stages, open each stage with `Kit.stageMap`. Put
what goes in and out in words. Never draw a local input → step → output diagram.

## Report variant

When the content is findings (an experiment, a comparison, a study), the lede
states the answer, followed by at most three stat tiles. The sections present the
evidence, then method, then limitations.

## Writing

Follow "Writing" in SKILL.md. Every number carries its unit and baseline, and
every claim has a source or a derivation.

## Checklist

- [ ] `render_check.py` reports no `format-*`, `math-*` or `depth-tabs` issue.
- [ ] All math steps are visible without a click, and they read like a paper.
- [ ] Code plays, the running line lights up, and the right side matches that line.
- [ ] Each pipeline stage shows its place among all stages.
- [ ] At 390 px nothing scrolls sideways.
