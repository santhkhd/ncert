# ncert-learning-content

Public, versioned, read-only NCERT Chapter AI Notes content repository powering the **NCERT Smart Library** Android app.

## Directory Structure

```
ncert-learning-content/
  manifest.json
  catalogue/
    textbook-index.json
  schemas/
    chapter-schema.json
  tools/
    validator.py
    publisher.py
  .github/workflows/
    validate-and-update-manifest.yml
  class-01/ ... class-12/
    <subject>/
      chapter-01.json
```

## ChatGPT JSON Import & Publishing Workflow (Zero OpenAI API Dependency)

1. Generate a prompt for any chapter:
   ```bash
   python ../scripts/ncert_notes_pipeline/chatgpt_prompt_builder.py \
     --class-num 10 --subject Science --chapter 1 \
     --title "Chemical Reactions and Equations" \
     --pdf-url "https://ncert.nic.in/textbook/pdf/jesc101.pdf"
   ```
2. Paste into your existing ChatGPT interface and save the JSON output as e.g. `draft_ch1.json`.
3. Import, validate (10-point quality control), and place into `ncert-learning-content`:
   ```bash
   python ../scripts/ncert_notes_pipeline/importer.py \
     --file draft_ch1.json --repo-dir . --publish
   ```
   *(Or batch import a whole folder with `--batch-dir ./exports`.)*
4. Rebuild `manifest.json`:
   ```bash
   python tools/publisher.py --repo-dir . --export-catalogue \
     --raw-base-url "https://raw.githubusercontent.com/<YOUR_USER>/ncert-learning-content/main"
   ```
5. Publish securely via `git push` (GitHub Actions automatically re-validates every file and updates `manifest.json`) OR via CLI using an environment token (`GITHUB_TOKEN` — never hardcoded in the APK!):
   ```bash
   set GITHUB_TOKEN=ghp_xxx
   python tools/publisher.py --repo-dir . --github-repo <YOUR_USER>/ncert-learning-content --publish-file class-10/science/chapter-01.json
   ```

## Mandatory Content Policy
- Unreviewed ChatGPT outputs must keep `"verified": false`. Set `"verified": true` only after human review.
- Every chapter JSON includes the mandatory educational disclaimer rendered at the top of the Android reader.
