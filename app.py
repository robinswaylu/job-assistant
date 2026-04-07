from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS
import os
import json
import pdfplumber
import docx
import re
import uuid
import time
import math
from datetime import datetime

app = Flask(__name__, static_folder='static')
CORS(app)

UPLOAD_FOLDER   = 'uploads'
DATA_FILE       = 'data/jobs.json'
RESUME_FILE     = 'data/resume.json'
SETTINGS_FILE   = 'data/settings.json'

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs('data', exist_ok=True)

# ── helpers ──────────────────────────────────────────────────────────────────

def load_json(path, default):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default

def save_json(path, data):
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)

def extract_text_pdf(path):
    text = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            t = page.extract_text()
            if t:
                text.append(t)
    return '\n'.join(text)

def extract_text_docx(path):
    doc = docx.Document(path)
    return '\n'.join(p.text for p in doc.paragraphs if p.text.strip())

def parse_resume(text):
    """Extract structured info from raw resume text."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    # Naive extraction — works well enough for most resumes
    name = lines[0] if lines else 'Unknown'

    email_match = re.search(r'[\w.+-]+@[\w-]+\.[a-z]{2,}', text, re.I)
    phone_match = re.search(r'(\+?\d[\d\s\-().]{7,15})', text)
    linkedin_match = re.search(r'linkedin\.com/in/[\w-]+', text, re.I)

    # Skills section
    skills = []
    skill_section = re.search(
        r'(skills?|technical skills?|core competencies)[:\n](.+?)(?=\n[A-Z]|\Z)',
        text, re.I | re.S
    )
    if skill_section:
        raw = skill_section.group(2)
        skills = [s.strip() for s in re.split(r'[,|\n•·]', raw) if 2 < len(s.strip()) < 40]

    # Experience keywords (job titles)
    exp_titles = re.findall(
        r'(engineer|developer|manager|analyst|designer|scientist|'
        r'architect|consultant|specialist|director|lead|intern)',
        text, re.I
    )
    exp_titles = list(dict.fromkeys([t.title() for t in exp_titles]))[:5]

    return {
        'name': name,
        'email': email_match.group(0) if email_match else '',
        'phone': phone_match.group(0).strip() if phone_match else '',
        'linkedin': linkedin_match.group(0) if linkedin_match else '',
        'skills': skills[:20],
        'experience_keywords': exp_titles,
        'full_text': text
    }

def score_match(resume, job_description):
    """Simple keyword overlap score 0-100."""
    if not resume.get('skills'):
        return 0
    desc_lower = job_description.lower()
    hits = sum(1 for s in resume['skills'] if s.lower() in desc_lower)
    return min(100, int((hits / max(len(resume['skills']), 1)) * 100))

def generate_cover_letter(resume, job):
    """Template-based cover letter (no API key needed)."""
    skills_str = ', '.join(resume.get('skills', [])[:5]) or 'relevant skills'
    exp_str = resume.get('experience_keywords', ['professional'])[0] if resume.get('experience_keywords') else 'professional'
    today = datetime.now().strftime('%B %d, %Y')

    return f"""{today}

Hiring Manager
{job.get('company', 'Company')}

Dear Hiring Manager,

I am writing to express my strong interest in the {job.get('title', 'position')} role at \
{job.get('company', 'your company')}. With my background as a {exp_str} and expertise in \
{skills_str}, I am confident I can make a meaningful contribution to your team.

Throughout my career, I have developed a strong foundation in {skills_str}. \
I am particularly drawn to {job.get('company', 'your company')} because of its \
reputation for innovation and commitment to excellence.

I would welcome the opportunity to discuss how my skills and experience align with your \
needs. Thank you for considering my application.

Sincerely,
{resume.get('name', 'Your Name')}
{resume.get('email', '')}
{resume.get('phone', '')}
"""

# ── routes ───────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')

@app.route('/api/resume/upload', methods=['POST'])
def upload_resume():
    if 'resume' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['resume']
    if not file.filename:
        return jsonify({'error': 'Empty filename'}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.pdf', '.docx'):
        return jsonify({'error': 'Only PDF and DOCX files are supported'}), 400

    path = os.path.join(UPLOAD_FOLDER, f'resume{ext}')
    file.save(path)

    try:
        text = extract_text_pdf(path) if ext == '.pdf' else extract_text_docx(path)
        resume = parse_resume(text)
        save_json(RESUME_FILE, resume)
        return jsonify({'success': True, 'resume': resume})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/resume', methods=['GET'])
def get_resume():
    resume = load_json(RESUME_FILE, None)
    if not resume:
        return jsonify({'error': 'No resume uploaded yet'}), 404
    return jsonify(resume)

@app.route('/api/jobs', methods=['GET'])
def get_jobs():
    jobs = load_json(DATA_FILE, [])
    return jsonify(jobs)

@app.route('/api/jobs', methods=['POST'])
def add_job():
    job = request.json
    job['id'] = str(uuid.uuid4())
    job['added_at'] = datetime.now().isoformat()
    job['status'] = job.get('status', 'saved')

    resume = load_json(RESUME_FILE, {})
    job['match_score'] = score_match(resume, job.get('description', ''))

    jobs = load_json(DATA_FILE, [])
    jobs.append(job)
    save_json(DATA_FILE, jobs)
    return jsonify(job)

@app.route('/api/jobs/<job_id>', methods=['PATCH'])
def update_job(job_id):
    jobs = load_json(DATA_FILE, [])
    for job in jobs:
        if job['id'] == job_id:
            job.update(request.json)
            save_json(DATA_FILE, jobs)
            return jsonify(job)
    return jsonify({'error': 'Not found'}), 404

@app.route('/api/jobs/<job_id>', methods=['DELETE'])
def delete_job(job_id):
    jobs = load_json(DATA_FILE, [])
    jobs = [j for j in jobs if j['id'] != job_id]
    save_json(DATA_FILE, jobs)
    return jsonify({'success': True})

@app.route('/api/jobs/clear', methods=['DELETE'])
def clear_all_jobs():
    save_json(DATA_FILE, [])
    return jsonify({'success': True})

# ── scraper ──────────────────────────────────────────────────────────────────

SCRAPE_MAX      = 25          # hard cap per session
SCRAPE_DELAY    = 2.0         # seconds between site requests (rate limit safety)
# Prefer Indeed first (no rate limiting), LinkedIn second
SCRAPE_SITES    = ['indeed', 'linkedin']

@app.route('/api/scrape', methods=['GET'])
def scrape_jobs_stream():
    """
    Server-Sent Events endpoint — streams live progress to the frontend
    while JobSpy collects results in the background.
    """
    search_term  = request.args.get('title', '').strip()
    location     = request.args.get('location', '').strip() or 'United States'
    hours_old    = int(request.args.get('hours_old', 72))
    results_want = min(int(request.args.get('max', 25)), SCRAPE_MAX)
    easy_apply   = request.args.get('easy_apply', '') == 'true'
    platforms_raw = request.args.get('platforms', '')
    # Use selected platforms, fallback to defaults, always cap to known valid ones
    # glassdoor needs login session — unsupported; google is handled via auto-built query
    VALID_SITES  = {'indeed', 'linkedin', 'zip_recruiter', 'google'}
    selected     = [p.strip() for p in platforms_raw.split(',') if p.strip() in VALID_SITES]
    sites        = selected if selected else list(SCRAPE_SITES)

    # Build Google search term automatically from user inputs
    hours_label  = {24: 'past 24 hours', 72: 'past 3 days', 168: 'past week'}.get(hours_old, 'past week')
    loc_part     = f'near {location}' if location and location.lower() != 'united states' else 'in United States'
    google_term  = f'{search_term} jobs {loc_part} {hours_label}'

    if not search_term:
        return jsonify({'error': 'Job title is required'}), 400

    def event_stream():
        def send(msg, type='log'):
            # SSE format: data: <json>\n\n
            payload = json.dumps({'type': type, 'message': msg})
            yield f'data: {payload}\n\n'

        try:
            from jobspy import scrape_jobs
            import pandas as pd
        except ImportError:
            yield from send('❌ JobSpy not installed. Run: pip install python-jobspy', 'error')
            return

        yield from send(f'🔍 Searching for "{search_term}" in "{location}"...')
        yield from send(f'⏱  Rate-limit safe mode: {SCRAPE_DELAY}s delay between requests')
        yield from send(f'📋 Sources: {", ".join(sites)} | Cap: {results_want} jobs | Easy Apply: {"Yes" if easy_apply else "No"}')
        yield from send('─' * 50)

        saved_count = 0
        skipped     = 0
        existing_jobs = load_json(DATA_FILE, [])
        existing_urls = {j.get('url', '') for j in existing_jobs}
        resume        = load_json(RESUME_FILE, {})

        for site in sites:
            if saved_count >= results_want:
                break

            remaining = results_want - saved_count
            yield from send(f'🌐 Scraping {site.title()}  (want {remaining} more)...')

            try:
                # Rate-limit safe: small delay before each site call
                time.sleep(SCRAPE_DELAY)

                kwargs = dict(
                    site_name        = [site],
                    search_term      = search_term,
                    location         = location,
                    results_wanted   = min(remaining * 2, 50),
                    hours_old        = hours_old,
                    country_indeed   = 'USA',
                    linkedin_fetch_description = False,
                    verbose          = 0,
                )
                # Google Jobs uses its own natural-language query param
                if site == 'google':
                    kwargs['google_search_term'] = google_term
                    kwargs.pop('hours_old', None)   # google ignores hours_old
                    yield from send(f'   🔎 Google query: "{google_term}"')

                # Easy Apply filter — supported on Indeed and LinkedIn only
                if easy_apply and site in ('indeed', 'linkedin'):
                    kwargs['easy_apply'] = True

                df = scrape_jobs(**kwargs)

                if df is None or df.empty:
                    yield from send(f'⚠️  No results from {site.title()} — may be rate-limited', 'warn')
                    continue

                yield from send(f'✅ {site.title()} returned {len(df)} raw listings')

                for _, row in df.iterrows():
                    if saved_count >= results_want:
                        break

                    url = str(row.get('job_url') or row.get('url') or '')

                    # Skip duplicates
                    if url and url in existing_urls:
                        skipped += 1
                        continue

                    # Build job object
                    job = {
                        'id'         : str(uuid.uuid4()),
                        'added_at'   : datetime.now().isoformat(),
                        'status'     : 'saved',
                        'source'     : site,
                        'title'      : str(row.get('title') or '').strip(),
                        'company'    : str(row.get('company') or '').strip(),
                        'location'   : str(row.get('location') or '').strip(),
                        'url'        : url,
                        'description': str(row.get('description') or '').strip()[:2000],
                        'salary'     : _fmt_salary(row),
                        'easy_apply' : bool(row.get('is_easy_apply') or row.get('easy_apply') or False),
                        'date_posted': str(row.get('date_posted') or '').strip(),
                    }

                    if not job['title']:
                        continue

                    job['match_score'] = score_match(resume, job['description'])
                    existing_jobs.append(job)
                    existing_urls.add(url)
                    saved_count += 1

                    yield from send(
                        f'  [{saved_count}/{results_want}] {job["title"]} @ {job["company"]} '
                        f'({job["location"]}) — {job["match_score"]}% match',
                        'job'
                    )

                    # Polite delay between processing each result
                    time.sleep(0.1)

            except Exception as e:
                yield from send(f'⚠️  {site.title()} error: {str(e)[:120]}', 'warn')
                continue

        # Persist all results
        save_json(DATA_FILE, existing_jobs)

        yield from send('─' * 50)
        yield from send(
            f'🎯 Done! Saved {saved_count} new jobs'
            + (f' ({skipped} duplicates skipped)' if skipped else ''),
            'done'
        )

    return Response(event_stream(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


def _fmt_salary(row):
    """Format salary info from JobSpy row into a readable string."""
    parts = []
    mn = row.get('min_amount')
    mx = row.get('max_amount')
    iv = row.get('interval') or ''
    if mn and not math.isnan(float(mn)):
        parts.append(f'${int(mn):,}')
    if mx and not math.isnan(float(mx)):
        parts.append(f'${int(mx):,}')
    salary = ' – '.join(parts)
    if salary and iv:
        salary += f'/{iv}'
    return salary


@app.route('/api/settings', methods=['GET'])
def get_settings():
    s = load_json(SETTINGS_FILE, {})
    # Never send the raw key to the frontend — just confirm it's set
    safe = {
        'provider': s.get('provider', ''),
        'key_set':  bool(s.get('api_key', '').strip()),
        'key_hint': ('••••' + s['api_key'][-4:]) if s.get('api_key') else '',
    }
    return jsonify(safe)

@app.route('/api/settings', methods=['POST'])
def save_settings():
    data = request.json or {}
    s    = load_json(SETTINGS_FILE, {})
    if 'provider' in data:
        s['provider'] = data['provider']
    if 'api_key' in data and data['api_key'].strip():
        s['api_key'] = data['api_key'].strip()
    if data.get('clear_key'):
        s['api_key'] = ''
    save_json(SETTINGS_FILE, s)
    return jsonify({'success': True,
                    'key_hint': ('••••' + s['api_key'][-4:]) if s.get('api_key') else ''})

def generate_cover_letter_ai(resume, job):
    """Generate a tailored cover letter using the configured AI provider."""
    s        = load_json(SETTINGS_FILE, {})
    provider = s.get('provider', '')
    api_key  = s.get('api_key', '').strip()

    if not api_key:
        raise ValueError('No API key configured. Go to Settings to add one.')

    # Build a rich prompt
    skills     = ', '.join(resume.get('skills', [])[:10]) or 'N/A'
    exp_titles = ', '.join(resume.get('experience_keywords', [])) or 'N/A'
    resume_txt = resume.get('full_text', '')[:3000]
    job_desc   = job.get('description', '')[:2000]

    prompt = f"""You are a professional career coach. Write a compelling, personalized cover letter.

RESUME SUMMARY:
Name: {resume.get('name', '')}
Skills: {skills}
Experience keywords: {exp_titles}
Full resume text (truncated):
{resume_txt}

JOB DETAILS:
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description:
{job_desc if job_desc else '(no description provided)'}

INSTRUCTIONS:
- Write a professional cover letter in 3-4 paragraphs
- Opening: express genuine interest in THIS specific role and company
- Middle: highlight 2-3 specific skills/experiences from the resume that directly match the job requirements
- Closing: confident call to action
- Tone: professional but personable, not generic
- Do NOT use filler phrases like "I am a hard worker" or "team player"
- Do NOT include a subject line, just the letter body starting from the date
- Sign off with the candidate's actual name and contact info
- Output only the cover letter text, nothing else"""

    if provider == 'anthropic':
        import anthropic
        client   = anthropic.Anthropic(api_key=api_key)
        message  = client.messages.create(
            model      = 'claude-haiku-4-5-20251001',
            max_tokens = 1024,
            messages   = [{'role': 'user', 'content': prompt}]
        )
        return message.content[0].text

    elif provider == 'openai':
        import openai
        client   = openai.OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model    = 'gpt-4o-mini',
            messages = [{'role': 'user', 'content': prompt}],
            max_tokens = 1024,
        )
        return response.choices[0].message.content

    else:
        raise ValueError(f'Unknown provider "{provider}". Choose anthropic or openai in Settings.')

def generate_tailor_resume_ai(resume, job):
    """Generate a tailored resume using the configured AI provider."""
    s        = load_json(SETTINGS_FILE, {})
    provider = s.get('provider', '')
    api_key  = s.get('api_key', '').strip()

    if not api_key:
        raise ValueError('No API key configured. Go to Settings to add one.')

    resume_txt = resume.get('full_text', '')[:4000]
    job_desc   = job.get('description', '')[:2000]

    prompt = f"""You are an expert resume writer and career coach. Rewrite and optimize the candidate's resume specifically tailored for the job listed below.

ORIGINAL RESUME:
{resume_txt}

JOB DETAILS:
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description:
{job_desc if job_desc else '(no description provided)'}

INSTRUCTIONS:
- Rewrite the resume to highlight experience and skills most relevant to this specific job
- Use keywords and terminology from the job description naturally throughout
- Prioritize and reorder bullet points to lead with the most relevant accomplishments
- Quantify achievements wherever possible (use placeholders like [X%] or [N] if specific numbers are not available in the original)
- Keep the same general structure (contact info, summary, experience, education, skills) but optimize content for this role
- Write a strong professional summary at the top tailored specifically to this role and company
- Do NOT invent experience or qualifications the candidate does not have
- Keep it concise — 1 to 2 pages worth of content
- Output the full tailored resume text only, ready to copy-paste"""

    if provider == 'anthropic':
        import anthropic
        client   = anthropic.Anthropic(api_key=api_key)
        message  = client.messages.create(
            model      = 'claude-haiku-4-5-20251001',
            max_tokens = 2048,
            messages   = [{'role': 'user', 'content': prompt}]
        )
        return message.content[0].text

    elif provider == 'openai':
        import openai
        client   = openai.OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model      = 'gpt-4o-mini',
            messages   = [{'role': 'user', 'content': prompt}],
            max_tokens = 2048,
        )
        return response.choices[0].message.content

    else:
        raise ValueError(f'Unknown provider "{provider}". Choose anthropic or openai in Settings.')


@app.route('/api/tailor-resume', methods=['POST'])
def tailor_resume():
    data   = request.json
    resume = load_json(RESUME_FILE, {})
    if not resume:
        return jsonify({'error': 'Upload a resume first'}), 400
    job = data.get('job', {})

    s = load_json(SETTINGS_FILE, {})
    if not s.get('api_key'):
        return jsonify({'error': 'No API key configured. Go to Settings to add one.'}), 400

    try:
        tailored = generate_tailor_resume_ai(resume, job)
        return jsonify({'tailored_resume': tailored})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/cover-letter', methods=['POST'])
def cover_letter():
    data   = request.json
    resume = load_json(RESUME_FILE, {})
    if not resume:
        return jsonify({'error': 'Upload a resume first'}), 400
    job = data.get('job', {})

    # Try AI generation first; fall back to template if no key configured
    s = load_json(SETTINGS_FILE, {})
    if s.get('api_key'):
        try:
            letter = generate_cover_letter_ai(resume, job)
            return jsonify({'cover_letter': letter, 'ai_generated': True})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    # Fallback: basic template
    letter = generate_cover_letter(resume, job)
    return jsonify({'cover_letter': letter, 'ai_generated': False})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5050))
    app.run(debug=False, host='0.0.0.0', port=port)
