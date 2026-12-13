/** The conversation on the Ask page. Kept outside the page, so an answer still arrives after switching to another page. */
import { useSyncExternalStore } from 'react';
import { ApiError, askLive, call } from '../api/client';
import type { AskAction, AskAnswer, Fix, Job, Step } from '../api/types';
import { cap, label, num, pct } from './format';
import { again, canRetry, explain, LANGUAGES, pause, reasonOf } from './problems';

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
  await find(text.trim());
}

/** A question changes nothing, so after a passing problem it is simply asked again. */
async function find(text: string) {
  start();
  try {
    const answer = await again(() => askLive(text, show), [1500, 4000], canRetry, waiting);
    language = answer.language;
    reply({ text: answer.answer, answer, actions: answer.actions });
  } catch (e) {
    sorry(e, { kind: 'ask', label: '', method: 'POST', path: '/ask/live', body: { text } });
  } finally {
    set({ busy: false, steps: [] });
  }
}

const waiting = (n: number, of: number) => begin(say('again', { n: String(n), of: String(of) }));

/** What went wrong in simple words, with a button to try again when that can help. */
function sorry(e: unknown, action?: AskAction, more: AskAction[] = []) {
  if (!(e instanceof ApiError)) console.error(e);
  reply({ tone: 'warn', text: explain(e, language), actions: [...(action && canRetry(e) ? [retryButton(action)] : []), ...more] });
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
  failed: ['The fix did not finish. {why}.', 'फिक्स पूरा नहीं हुआ। {why}.', 'Fix poora nahi hua. {why}.'],
  stillStarting: ['Still starting. The first time, the test box has to be prepared, which can take a few minutes', 'अभी शुरू हो रहा है। पहली बार टेस्ट बॉक्स तैयार करने में कुछ मिनट लगते हैं', 'Abhi shuru ho raha hai. Pehli baar test box taiyaar karne mein kuch minute lagte hain'],
  again: ['That did not work. Trying again ({n} of {of})', 'यह नहीं हुआ। फिर कोशिश कर रहा हूँ ({of} में से {n})', 'Yeh nahi hua. Phir try kar raha hoon ({of} mein se {n})'],
  dockerWait: ['Docker is not ready yet. Trying again ({n} of {of})', 'Docker अभी तैयार नहीं है। फिर कोशिश कर रहा हूँ ({of} में से {n})', 'Docker abhi ready nahi hai. Phir try kar raha hoon ({of} mein se {n})'],
  dockerStart: ['Getting Docker ready. Installing it can take several minutes. If your computer asks for permission or shows Docker\'s terms, please accept', 'Docker तैयार कर रहा हूँ। इंस्टॉल होने में कई मिनट लग सकते हैं। कंप्यूटर अनुमति माँगे या Docker की शर्तें दिखाए, तो स्वीकार कीजिए', 'Docker ready kar raha hoon. Install hone mein kai minute lag sakte hain. Computer permission maange ya Docker ki terms dikhaye, to accept kijiye'],
  dockerReady: ['Docker is ready', 'Docker तैयार है', 'Docker ready hai'],
  dockerLater: ['Docker is installed, but it is not ready yet. Look for its window and accept its terms. If it asks you to restart the computer, do that and open this app again. Then press Try again.', 'Docker इंस्टॉल है, पर अभी तैयार नहीं है। उसकी विंडो देखिए और शर्तें स्वीकार कीजिए। वह कंप्यूटर दोबारा चालू करने को कहे, तो वैसा करके यह ऐप फिर खोलिए। फिर "फिर कोशिश करें" दबाइए।', 'Docker install hai, par abhi ready nahi hai. Uski window dekhiye aur terms accept kijiye. Wo computer restart karne ko kahe, to restart karke yeh app phir kholiye. Phir "Phir try karein" dabaiye.'],
  dockerFailed: ['Docker could not be installed. Check the internet connection and try again, or install it from https://www.docker.com/products/docker-desktop and open this app again.', 'Docker इंस्टॉल नहीं हो सका। इंटरनेट देखकर फिर कोशिश कीजिए, या https://www.docker.com/products/docker-desktop से इंस्टॉल करके यह ऐप फिर खोलिए।', 'Docker install nahi ho saka. Internet check karke phir try kijiye, ya https://www.docker.com/products/docker-desktop se install karke yeh app phir kholiye.'],
  reconnect: ['Lost contact. Connecting again', 'संपर्क टूट गया। फिर जोड़ रहा हूँ', 'Contact toot gaya. Phir se jod raha hoon'],
  reconnected: ['Connected again', 'फिर जुड़ गया', 'Phir se jud gaya'],
  lostFix: ['I lost contact while the fix was running, so I do not know how it ended. Check that the program is still open, then stop the test, or look at its stress in the chart.', 'फिक्स के बीच में संपर्क टूट गया, इसलिए मुझे नहीं पता कि नतीजा क्या रहा। देखिए कि प्रोग्राम खुला है, फिर टेस्ट रोकिए या चार्ट में उसका स्ट्रेस देखिए।', 'Fix ke beech mein contact toot gaya, isliye mujhe nahi pata ki result kya raha. Dekhiye ki program khula hai, phir test rokiye ya chart mein uska stress dekhiye.'],
  restarted: ['The program was restarted while the fix was running, so its result is lost. The new limits may still be on the test. Stop the test and start a new one.', 'फिक्स के बीच में प्रोग्राम फिर से शुरू हुआ, इसलिए नतीजा नहीं मिला। टेस्ट पर नई सीमाएँ अब भी लगी हो सकती हैं। उसे रोककर नया शुरू कीजिए।', 'Fix ke beech mein program phir se start hua, isliye result nahi mila. Test par nayi limits ab bhi lagi ho sakti hain. Use rokkar naya start kijiye.'],
  gaveUp: ['I stopped the fix and put the old settings back. The reason: {why}.', 'मैंने फिक्स रोककर पुरानी सेटिंग वापस ला दी है। कारण: {why}.', 'Maine fix rokkar purani settings wapas la di hain. Reason: {why}.'],
  crashed: ['The test stopped by itself during the fix, so there is nothing left to fix. You can start a new one.', 'फिक्स के दौरान टेस्ट अपने आप बंद हो गया, इसलिए ठीक करने को कुछ नहीं बचा। आप नया शुरू कर सकते हैं।', 'Fix ke dauraan test apne aap band ho gaya, isliye theek karne ko kuch nahi bacha. Aap naya start kar sakte hain.'],
  notUndone: ['The fix did not finish, and I could not put the old settings back. The reason: {why}. When that is solved, press Undo the fix, or stop the test.', 'फिक्स पूरा नहीं हुआ और पुरानी सेटिंग भी वापस नहीं आ सकी। कारण: {why}. यह ठीक होने पर "फिक्स वापस लें" दबाइए या टेस्ट रोकिए।', 'Fix poora nahi hua aur purani settings bhi wapas nahi aa saki. Reason: {why}. Yeh theek hone par "Fix wapas lein" dabaiye ya test rokiye.'],
  partly: ['Not every old setting could be put back. Stop the test to remove what is left. Your own programs are not affected.', 'हर पुरानी सेटिंग वापस नहीं आ सकी। जो बचा है उसे हटाने के लिए टेस्ट रोकिए। आपके अपने प्रोग्राम पर कोई असर नहीं है।', 'Har purani setting wapas nahi aa saki. Jo bacha hai use hatane ke liye test rokiye. Aapke apne programs par koi asar nahi hai.'],
  gone: ['That test is already gone, so there is nothing to undo.', 'वह टेस्ट पहले ही हट चुका है, इसलिए वापस लेने को कुछ नहीं है।', 'Wo test pehle hi hat chuka hai, isliye wapas lene ko kuch nahi hai.'],
  bAgain: ['Try again', 'फिर कोशिश करें', 'Phir try karein'],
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
  const text = SAY[key][Math.max(0, LANGUAGES.indexOf(language))];
  return Object.entries(values).reduce((t, [k, v]) => t.replace(`{${k}}`, () => v), text);
}

const fixButton = (container: string): AskAction => ({ kind: 'fix', label: say('bFix'), method: 'POST', path: '/fix/apply', body: { container } });
const stopButton = (container: string): AskAction => ({ kind: 'stop', label: say('bStop'), method: 'DELETE', path: `/workloads/${container}`, body: null });

const retryButton = (action: AskAction): AskAction => ({ ...action, label: say('bAgain') });
const undoButton = (fix_id: string): AskAction => ({ kind: 'undo', label: say('bUndo'), method: 'POST', path: '/fix/rollback', body: { fix_id } });
/** A reason from the backend, ready to stand in the middle of a sentence. */
const why = (text: unknown) => String(text || 'unknown').trim().replace(/\.$/, '');
const anyFailed = (restored?: Record<string, string>) => Object.values(restored ?? {}).some((v) => String(v).startsWith('failed'));

const WAIT = { start: 'starting', fix: 'fixing', undo: 'undoing', stop: 'stopping', ask: 'again', docker: 'dockerStart' } as const;

/** Waits for the fix; the line in the chart is drawn when the new limits are on and measuring starts. */
async function finished(id: string): Promise<Job<Record<string, any>>> {
  for (let marked = false, lostAt = 0; ; ) {
    let job: Job<Record<string, any>>;
    try {
      job = await call<Job<Record<string, any>>>('GET', `/jobs/${id}`, undefined, 30000, true);
    } catch (e) {
      if (!canRetry(e)) throw e;
      if (!lostAt) begin(say('reconnect')); // the fix itself goes on without us, so keep asking for a while
      lostAt ||= Date.now();
      if (Date.now() - lostAt > 60000) throw e;
      await pause(2000);
      continue;
    }
    if (lostAt) result(say('reconnected'));
    lostAt = 0;
    if (job.status === 'done' || job.status === 'failed') return job;
    if (job.progress && !marked) {
      marked = true;
      set({ marks: [...chat.marks, { t: Date.now(), text: say('mFix') }] });
      begin(say('measuring'));
    }
    await pause(1000);
  }
}

const boxes = async () => (await call<{ workloads: { container?: string }[] }>('GET', '/workloads', undefined, 30000, true)).workloads.map((w) => String(w.container));

/** The connection gave up, but the backend goes on starting the test: wait until it is there. */
async function appears(before: string[], e: unknown): Promise<Record<string, any>> {
  for (const until = Date.now() + 300000; Date.now() < until; await pause(3000)) {
    const container = (await boxes().catch(() => [])).find((c) => !before.includes(c));
    if (container) return { container };
  }
  throw e;
}

/** Runs the button the person pressed and says in simple words what happened. */
export async function run(action: AskAction, messageId: number) {
  if (chat.busy) return;
  set({ messages: chat.messages.map((m) => (m.id === messageId ? { ...m, used: true } : m)) });
  if (action.kind === 'ask') return find(String(action.body?.text));
  let goOn: string | undefined;
  start();
  begin(say(WAIT[action.kind]));
  try {
    // with Docker off nothing was started or changed, so it is safe to press again for the person while Docker starts
    const before = action.kind === 'start' ? await boxes().catch(() => []) : [];
    const r = await again(
      () => call<Record<string, any>>(action.method, action.path, action.body ?? undefined, 600000, true),
      [4000, 6000, 8000, 10000],
      (e) => (e as ApiError).code === 'docker_unavailable' && reasonOf(e) === 'not_running',
      (n, of) => begin(say('dockerWait', { n: String(n), of: String(of) })),
    ).catch((e) => {
      if (action.kind !== 'start' || (e as ApiError).code !== 'gateway') throw e;
      begin(say('stillStarting'));
      return appears(before, e);
    });
    if (action.kind === 'docker') {
      const got = (await finished(r.job_id)).result;
      if (!got?.ready) return reply({ tone: 'warn', text: say(got?.installed ? 'dockerLater' : 'dockerFailed'), actions: [retryButton(action)] });
      result(say('dockerReady'));
      goOn = chat.messages.filter((m) => m.from === 'you').at(-1)?.text;
    } else if (action.kind === 'start') {
      watchBox(r.container);
      reply({ text: say('started'), actions: [fixButton(r.container), stopButton(r.container)] });
    } else if (action.kind === 'stop') {
      if (chat.box && action.path.endsWith(chat.box)) watchBox(null);
      reply({ tone: 'ok', text: say('stopped') });
    } else if (action.kind === 'undo') {
      const fix = r as Fix;
      const restored = r.restored as Record<string, string> | undefined;
      if (restored?.container) return reply({ text: say('gone') });
      set({ marks: [...chat.marks, { t: Date.now(), text: say('mUndo') }] });
      if (anyFailed(restored)) return reply({ tone: 'warn', text: say('partly'), actions: [stopButton(fix.container)] });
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
    else sorry(e, action);
  } finally {
    set({ busy: false, steps: [] });
  }
  if (goOn) await find(goOn); // Docker is ready now: carry on with what the person asked for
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
  let job: Job<Record<string, any>>;
  try {
    job = await finished(started.job_id);
  } catch (e) {
    return reply({ tone: 'warn', text: say((e as ApiError).code === 'not_found' ? 'restarted' : 'lostFix'), actions: [stopButton(box)] });
  }
  const r = job.result;
  if (r?.enforced) result(limits(Object.keys(r.enforced)), applying);
  if (r?.history?.length) result(say('stress', { path: [r.stress_before?.worst, ...r.history.map((h: { worst: number }) => h.worst)].map((v) => num(v, 2)).join(' → ') }));
  if (job.status === 'failed' || !r) return reply({ tone: 'warn', text: say('failed', { why: why(job.error) }), actions: [retryButton(action), stopButton(box)] });
  if (r.dry_run)
    return reply({ text: say('practice'), actions: [stopButton(box)] });
  const before = num(r.stress_before?.worst, 2);
  const after = num(r.stress_after?.worst, 2);
  if (r.recovered)
    reply({
      tone: 'ok',
      text: say('worked', { before, after, s: num(r.recovery_time_s, 0) }),
      actions: [undoButton(r.fix_id), stopButton(box)],
    });
  else if (r.rollback_error) reply({ tone: 'warn', text: say('notUndone', { why: why(r.rollback_error) }), actions: [undoButton(r.fix_id), stopButton(box)] });
  else if (r.crashed) reply({ tone: 'warn', text: say('crashed') });
  else if (anyFailed(r.rollback?.restored)) reply({ tone: 'warn', text: say('partly'), actions: [stopButton(box)] });
  else if (r.problem) reply({ tone: 'warn', text: say('gaveUp', { why: why(r.problem) }), actions: [retryButton(action), stopButton(box)] });
  else reply({ tone: 'warn', text: say('noHelp', { before, after }), actions: [stopButton(box)] });
}
