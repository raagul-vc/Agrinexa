# Oil Palm Inflorescence Label Review – Instructions for the Agronomist

Thank you for helping. This review takes about **30–40 minutes**.

## Why we need you
We are building an AI tool that finds oil palm inflorescences in smartphone photos and videos.
The public dataset we used has two labels that look very similar: **"Flower"** and **"Abnormal"**.
The AI confuses them often. We need an expert to tell us what these images really show, so we can
define clear labels and, later, separate male and female inflorescences.

## What you receive
* `sheets/sheet_01.jpg` … `sheet_07.jpg` – 80 numbered crops (#1–#80). The small picture on the right of
  each crop shows the full camera frame, with a **red box** marking where the crop comes from.
* `review_form.csv` – open in Excel. One row per crop number.

The images come from smartphone videos of young palms (1–3 m) in Central Kalimantan, Indonesia (2023).
Some crops are blurry; that is normal – please mark them as "not clear".
The crops are in random order on purpose, so the current dataset label is not shown.

## For each crop number, fill in

| Column | Choose one |
|---|---|
| what_is_it | `male_inflorescence`, `female_inflorescence`, `young_bunch`, `abnormal_bunch`, `dried_or_rotten_inflorescence`, `not_sure`, `other` |
| stage_if_inflorescence | `pre_anthesis`, `anthesis`, `post_anthesis`, `not_sure` (leave empty if not an inflorescence) |
| image_clear_enough | `yes` / `no` |
| notes | anything useful (e.g. "male, post-anthesis, spikelets dried", "female with visible stigmas") |

## Two short questions (please answer at the bottom of the form or by message)
1. From a normal smartphone photo at 1–2 m distance, can **male vs female** inflorescences be told apart
   reliably? What visual signs do you use?
2. Which stages matter most for judging pollination conditions in the field?

## Please return
The filled `review_form.csv` (and answers to the two questions).
