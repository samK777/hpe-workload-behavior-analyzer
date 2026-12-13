/** The conversation on the Ask page. Kept outside the page, so an answer still arrives after switching to another page. */
import { useSyncExternalStore } from 'react';
import { ApiError, askLive, call } from '../api/client';
import type { AskAction, AskAnswer, Fix, Job, Step } from '../api/types';
import { cap, label, num, pct } from './format';

export interface Message {
  id: number;
  from: 'you' | 'agent';
  text: string;
  tone?: 'ok' | 'warn';
  answer?: AskAnswer;
  actions?: AskAction[];
  used?: boolean;
  /** what was done to get here, and how long it took */
  steps?: Step[];
  seconds?: number;
}

export interface Sample {
  t: number;
  stress: number;
}

interface Chat {
  messages: Message[];
  busy: boolean;
  /** progress lines of the work going on now */
  steps: Step[];
  /** the test container whose stress is shown live */
  box: string | null;
  /** when a fix or undo was applied, for the line in the chart */
  marks: { t: number; text: string }[];
}

let chat: Chat = { messages: [], busy: false, steps: [], box: null, marks: [] };
let next = 1;
const listeners = new Set<() => void>();

function set(change: Partial<Chat>) {
  chat = { ...chat, ...change };
  listeners.forEach((l) => l());
}

function add(m: Omit<Message, 'id'>) {
  set({ messages: [...chat.messages, { ...m, id: next++ }] });
}

/** An answer, together with the progress lines that led to it. */
function reply(m: Omit<Message, 'id' | 'from'>) {
  add({ ...m, from: 'agent', steps: chat.steps, seconds: (Date.now() - began) / 1000 });
}

let began = 0;
function start(change: Partial<Chat> = {}) {
  began = Date.now();
  set({ ...change, busy: true, steps: [] });
}

/** A progress line from the backend: a new one, or the result of one already shown. */
function show(step: Step) {
  set({ steps: [...chat.steps.slice(0, step.n), step] });
}
const begin = (text: string) => show({ n: chat.steps.length, text, result: null });
const result = (text: string, n = chat.steps.length - 1) => set({ steps: chat.steps.map((s) => (s.n === n ? { ...s, result: text } : s)) });

export function useChat() {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => chat,
  );
}

export const clearChat = () => set({ messages: [] });
export const watchBox = (box: string | null) => box !== chat.box && set({ box, marks: [] });

export async function ask(text: string) {
  if (chat.busy || !text.trim()) return;
  add({ from: 'you', text: text.trim() });
  start();
  try {
    const answer = await askLive(text.trim(), show);
    language = answer.language;
    reply({ text: answer.answer, answer, actions: answer.actions });
  } catch (e) {
    reply({ tone: 'warn', text: (e as Error).message });
  } finally {
    set({ busy: false, steps: [] });
  }
}

/** What is said after a button is pressed: English, Hindi and Hinglish, like the answers of the backend. */
const SAY = {
  starting: ['Starting the test. The very first time takes a minute or two', 'टेस्ट शुरू हो रहा है। पहली बार में एक-दो मिनट लगते हैं', 'Test shuru ho raha hai. Pehli baar mein ek-do minute lagte hain'],
  fixing: ['Measuring the test and choosing a safe fix', 'टेस्ट को माप रहा हूँ और सुरक्षित फिक्स चुन रहा हूँ', 'Test ko maap raha hoon aur safe fix chun raha hoon'],
  chosen: ['{who}. Passed the safety check', '{who}। सुरक्षा जाँच में पास', '{who}. Safety check mein pass'],
  applying: ['Setting the new limits', 'नई सीमाएँ लगा रहा हूँ', 'Nayi limits laga raha hoon'],
  measuring: ['Measuring again to see if it helped', 'फिर से माप रहा हूँ कि फ़ायदा हुआ या नहीं', 'Phir se maap raha hoon ki fayda hua ya nahi'],
  stress: ['Stress: {path}', 'स्ट्रेस: {path}', 'Stress: {path}'],
  steps: ['{n} steps, {s} seconds', '{n} कदम, {s} सेकंड', '{n} steps, {s} second'],
  undoing: ['Putting the old settings back', 'पुरानी सेटिंग वापस ला रहा हूँ', 'Purani settings wapas la raha hoon'],
  stopping: ['Stopping the test', 'टेस्ट रोक रहा हूँ', 'Test rok raha hoon'],
  started: ['The test is running. Watch its stress go up in the chart. Give it a few seconds, then press Fix it.', 'टेस्ट चल रहा है। चार्ट में उसका स्ट्रेस बढ़ते देखिए। कुछ सेकंड रुकिए, फिर "ठीक करें" दबाइए।', 'Test chal raha hai. Chart mein uska stress badhte dekhiye. Kuch second rukiye, phir "Theek karein" dabaiye.'],
  stopped: ['The test is stopped. Everything is back to normal.', 'टेस्ट रुक गया है। सब पहले जैसा है।', 'Test ruk gaya hai. Sab pehle jaisa hai.'],
  undone: ['Done. The old settings are back, so the stress will rise again.', 'हो गया। पुरानी सेटिंग वापस आ गई है, इसलिए स्ट्रेस फिर बढ़ेगा।', 'Ho gaya. Purani settings wapas aa gayi hain, isliye stress phir badhega.'],
  review: [
    'I did not apply anything. No fix is predicted to work at least 80% of the time, so a person has to decide. You can let me try the best one. If it does not help, I put everything back.',
    'मैंने कुछ नहीं बदला। किसी फिक्स के सफल होने का अनुमान 80% से ज़्यादा नहीं है, इसलिए फ़ैसला आपका है। आप मुझे सबसे अच्छा वाला आज़माने दे सकते हैं। फ़ायदा नहीं हुआ तो सब पहले जैसा कर दूँगा।',
    'Maine kuch nahi badla. Kisi fix ke safal hone ka andaaza 80% se zyada nahi hai, isliye faisla aapka hai. Aap mujhe sabse achha wala try karne de sakte hain. Fayda nahi hua to sab pehle jaisa kar dunga.',
  ],
  calm: ['The test is calm right now, so there is nothing to fix. If you just started it, wait a few seconds and try again.', 'टेस्ट अभी शांत है, इसलिए ठीक करने के लिए कुछ नहीं है। अभी शुरू किया है तो कुछ सेकंड रुककर फिर कोशिश कीजिए।', 'Test abhi calm hai, isliye theek karne ke liye kuch nahi hai. Abhi shuru kiya hai to kuch second rukkar phir try kijiye.'],
  failed: ['The fix could not run: {why}', 'फिक्स नहीं चल सका: {why}', 'Fix nahi chal saka: {why}'],
  practice: ['This was a practice run, so nothing was changed. To allow real fixes on test boxes, set AUTO_APPLY=true and start again.', 'यह सिर्फ़ अभ्यास था, कुछ बदला नहीं गया। असली फिक्स के लिए AUTO_APPLY=true करके फिर शुरू कीजिए।', 'Yeh sirf practice thi, kuch badla nahi gaya. Asli fix ke liye AUTO_APPLY=true karke phir shuru kijiye.'],
  worked: ['It worked. The stress fell from {before} to {after} in {s} seconds. Below 0.30 is healthy.', 'काम हो गया। स्ट्रेस {s} सेकंड में {before} से गिरकर {after} हो गया। 0.30 से नीचे ठीक माना जाता है।', 'Kaam ho gaya. Stress {s} second mein {before} se girkar {after} ho gaya. 0.30 se neeche theek maana jaata hai.'],
  noHelp: ['It did not help enough: the stress was {before} before and {after} after. I put the old settings back.', 'इससे ज़्यादा फ़ायदा नहीं हुआ: स्ट्रेस पहले {before} था और बाद में {after}। मैंने पुरानी सेटिंग वापस ला दी है।', 'Isse zyada fayda nahi hua: stress pehle {before} tha aur baad mein {after}. Maine purani settings wapas la di hain.'],
  bFix: ['Fix it', 'ठीक करें', 'Theek karein'],
  bStop: ['Stop the test', 'टेस्ट रोकें', 'Test rokein'],
  bUndo: ['Undo the fix', 'फिक्स वापस लें', 'Fix wapas lein'],
  bTry: ['Try the best one anyway', 'फिर भी सबसे अच्छा आज़माएँ', 'Phir bhi sabse achha try karein'],
  mFix: ['Fix', 'फिक्स', 'Fix'],
  mUndo: ['Undo', 'वापस', 'Undo'],
} satisfies Record<string, [string, string, string]>;

/** The name of the summary line above an answer. */
export const stepsLine = (m: Message) => say('steps', { n: String(m.steps?.length ?? 0), s: num(m.seconds, 1) });

let language = 'English';
function say(key: keyof typeof SAY, values: Record<string, string> = {}): string {
  const text = SAY[key][Math.max(0, ['English', 'Hindi', 'Hinglish'].indexOf(language))];
  return Object.entries(values).reduce((t, [k, v]) => t.replace(`{${k}}`, v), text);
}

const fixButton = (container: string): AskAction => ({ kind: 'fix', label: say('bFix'), method: 'POST', path: '/fix/apply', body: { container } });
const stopButton = (container: string): AskAction => ({ kind: 'stop', label: say('bStop'), method: 'DELETE', path: `/workloads/${container}`, body: null });

const WAIT = { start: 'starting', fix: 'fixing', undo: 'undoing', stop: 'stopping' } as const;

/** Waits for the fix; the line in the chart is drawn when the new limits are on and measuring starts. */
async function finished(id: string): Promise<Job<Record<string, any>>> {
  for (let marked = false; ; ) {
    const job = await call<Job<Record<string, any>>>('GET', `/jobs/${id}`);
    if (job.status === 'done' || job.status === 'failed') return job;
    if (job.progress && !marked) {
      marked = true;
      set({ marks: [...chat.marks, { t: Date.now(), text: say('mFix') }] });
      begin(say('measuring'));
    }
    await new Promise((ok) => setTimeout(ok, 1000));
  }
}

/** Runs the button the person pressed and says in simple words what happened. */
export async function run(action: AskAction, messageId: number) {
  if (chat.busy) return;
  start({ messages: chat.messages.map((m) => (m.id === messageId ? { ...m, used: true } : m)) });
  begin(say(WAIT[action.kind]));
  try {
    const r = await call<Record<string, any>>(action.method, action.path, action.body ?? undefined, 600000);
    if (action.kind === 'start') {
      watchBox(r.container);
      reply({ text: say('started'), actions: [fixButton(r.container), stopButton(r.container)] });
    } else if (action.kind === 'stop') {
      if (chat.box && action.path.endsWith(chat.box)) watchBox(null);
      reply({ tone: 'ok', text: say('stopped') });
    } else if (action.kind === 'undo') {
      const fix = r as Fix;
      set({ marks: [...chat.marks, { t: Date.now(), text: say('mUndo') }] });
      reply({ tone: 'ok', text: say('undone'), actions: [fixButton(fix.container), stopButton(fix.container)] });
    } else await fix(action, r);
  } catch (e) {
    const err = e as ApiError;
    if (err.code === 'needs_review')
      reply({
        tone: 'warn',
        text: say('review'),
        actions: [{ ...action, label: say('bTry'), body: { ...action.body, approve_review: true } }],
      });
    else if (err.code === 'no_problem')
      reply({ text: say('calm'), actions: [action] });
    else reply({ tone: 'warn', text: err.message });
  } finally {
    set({ busy: false, steps: [] });
  }
}

const SOURCES: Record<string, string> = { member1: 'Optimiser 1 (learned action)', member2: 'Optimiser 2 (searched settings)', search: 'Optimiser 2 (new search for this stress)' };

async function fix(action: AskAction, started: Record<string, any>) {
  const box = String(action.body?.container);
  watchBox(box);
  const limits = (names: string[]) => names.map((k) => `${label(k.replace('_cap', ''))} ${k.endsWith('_cap') ? pct(started.settings[k]) : num(started.settings[k], k === 'workers' ? 0 : 2)}`).join(', ');
  const who = String(started.source).split(',')[0];
  result(say('chosen', { who: SOURCES[who] ?? cap(who) }));
  begin(say('applying'));
  const applying = chat.steps.length - 1;
  const job = await finished(started.job_id);
  const r = job.result;
  if (r?.enforced) result(limits(Object.keys(r.enforced)), applying);
  if (r?.history?.length) result(say('stress', { path: [r.stress_before?.worst, ...r.history.map((h: { worst: number }) => h.worst)].map((v) => num(v, 2)).join(' → ') }));
  if (job.status === 'failed' || !r) return reply({ tone: 'warn', text: say('failed', { why: job.error ?? '' }) });
  if (r.dry_run)
    return reply({ text: say('practice'), actions: [stopButton(box)] });
  const before = num(r.stress_before?.worst, 2);
  const after = num(r.stress_after?.worst, 2);
  if (r.recovered)
    reply({
      tone: 'ok',
      text: say('worked', { before, after, s: num(r.recovery_time_s, 0) }),
      actions: [{ kind: 'undo', label: say('bUndo'), method: 'POST', path: '/fix/rollback', body: { fix_id: r.fix_id } }, stopButton(box)],
    });
  else reply({ tone: 'warn', text: say('noHelp', { before, after }), actions: [stopButton(box)] });
}
