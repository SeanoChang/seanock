# Study

A Study page is a review page for an exam or a course: the words, what each
lecture says, what is still missing, and questions that are hard to guess. The
reader comes back to it many times and jumps around in it, so the contents bar
and the section kinds matter more than a reading order.

Use it for "exam review", "final review", "midterm review", "course review" or
"study page". A single topic to understand, with decisions and checks on the
way, is a Learn page. An explanation with no questions is a Guide.

## Shell

Declare `<meta name="va:format" content="study">`. Start from
`templates/study.src.html`. It is the docs shell (`references/learn.md`,
"Shell"): `.docs`, `.docs-side`, and `.docs-main` with one `.doc-page` for each
section, and `Kit.docs()`.

Each `.doc-page` has `id`, `data-group`, `data-title`, and two more attributes
that the contents bar shows:

- `data-kind`: the icon of the section. `lecture`, `words`, `table`, `gaps`,
  `plan`, `steps`, `map` or `questions`.
- `data-hue`: the colour of the section. `blue`, `teal`, `violet`, `orange`,
  `yellow` or `slate`. Use one hue for one topic on the whole page. A hue never
  carries a meaning alone: the section has a title and an icon too.

The page is one column in two widths (SKILL.md, "One column, two widths"). Do
not give a block a width of its own.

## Parts

A lecture section, in this order:

1. **The head.** `.doc-head` with the lecture as the eyebrow, the title, and a
   lede of two or three sentences. Mark the three or four phrases that hold
   the idea with `<mark>`.
2. **Words first.** A `.note` whose kicker says "Words first", with a
   `dl.halves` of the basic terms that the lecture uses and does not define.
   In a wide column the terms sit two by two. Four to six terms. Each `dd`
   starts with the full name in `<b>`, then one or two short sentences.
3. **Rows.** A `dl.rows` with "Problem", "Parts" and "Result, and next". One
   `span` for each sentence group inside a `dd`. Never write these three as a
   row of cards (`card-row`).
4. **Words of this lecture.** A `dl.rows.terms`: the term and a short fact
   under it on the left, what it does on the right, and a `span.like` with an
   everyday comparison.

```html
<div class="note" data-toc="Words first">
  <p class="note-kicker"><span data-icon="words" data-size="16"></span><span>Words first · the lecture uses these four</span></p>
  <dl class="halves">
    <dt>VPN</dt><dd><b>Virtual page number.</b> The high bits of a virtual address.</dd>
    …
  </dl>
</div>
```

A **gap list** shows what is still missing, sorted by risk. Each level is a
group: a `p.group-head` with a meter (`span.cells`, three cells, the empty ones
with `class="off"`), the level in words, and the count. Under it a
`dl.rows.gaps`: the name of the gap and the evidence for it on the left, what
to study on the right. The level is always written as a word. The filled cells
and the hue repeat it and never replace it.

```html
<div class="stack" data-hue="orange" data-toc="High risk">
  <p class="group-head"><span class="cells" aria-hidden="true"><i></i><i></i><i></i></span><b>High risk</b><span>2 gaps · do these first</span></p>
  <dl class="rows gaps">
    <dt><b>Page replacement</b><span>No note yet</span></dt>
    <dd><span>Definitions with <mark>near-identical wording</mark>.</span></dd>
  </dl>
</div>
```

`data-toc` on a group or a note puts it in the outline under the sidebar link.

A **comparison** is a `table.table.fold` (SKILL.md, "Blocks"). Keep prose out
of small cells: a cell holds a phrase.

The **questions** are the last section: an empty `div.quiz` filled by
`Kit.quiz` (SKILL.md, "Review questions are hard to guess"). A Study page with
no quiz is an error (`study-no-question`). Mark that section
`data-check="none"`; the other sections need no check of their own.

## Rules

- **Facts come from the course material.** A section built from a textbook and
  not from the lecture says so in a `.note`.
- **Math** is a `.worked` block (`references/guide.md`, "Math"): every line open, never
  in a stepper. A past exam or a practice exam is one `.worked` block for each problem.
- **A mechanism** is a figure, not a list of steps in a code font.
- **No decisions on the way.** A Study page does not gate sections or ask
  before it tells; `.decide` is for a Learn page. The questions come at the
  end, in the quiz.

## Checklist

- [ ] `va:format` is `study`, and every section has `data-kind` and `data-hue`.
- [ ] Each lecture section opens with its words, then rows.
- [ ] Each risk level of the gap list is a word, with the meter beside it.
- [ ] The last section is a `Kit.quiz`; every wrong option has a belief and a why.
- [ ] `render_check.py` reports no error and no warning.
- [ ] At 390 px nothing scrolls sideways; in wide mode every block reaches the edge of the column.
