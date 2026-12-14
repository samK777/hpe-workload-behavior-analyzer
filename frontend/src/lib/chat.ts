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

/** One thing at a time in each lane: a question, a change to the test boxes, getting Docker ready. The lanes do not wait for each other. */
export type Lane = 'ask' | 'tests' | 'docker';
export const laneOf = (a: AskAction): Lane => (a.kind === 'ask' || a.kind === 'docker' ? a.kind : 'tests');

interface Work {
  id: number;
  lane: Lane;
  /** progress lines so far */
  steps: Step[];
}

interface Chat {
  messages: Message[];
  /** what is going on now */
  works: Work[];
  /** the test container whose stress is shown live */
  box: string | null;
  /** when a fix or undo was applied, for the line in the chart */
  marks: { t: number; text: string }[];
}

let chat: Chat = { messages: [], works: [], box: null, marks: [] };
let next = 1;
const listeners = new Set<() => void>();

function set(change: Partial<Chat>) {
  chat = { ...chat, ...change };
  listeners.forEach((l) => l());
}

function add(m: Omit<Message, 'id'>) {
  set({ messages: [...chat.messages, { ...m, id: next++ }] });
}

export const busy = (lane: Lane, works = chat.works) => works.some((w) => w.lane === lane);

/** Starts a piece of work with its own progress lines, so that several can go on next to each other. */
function start(lane: Lane) {
  const id = next++;
  const began = Date.now();
  const steps = () => chat.works.find((w) => w.id === id)?.steps ?? [];
  const put = (to: Step[]) => set({ works: chat.works.map((w) => (w.id === id ? { ...w, steps: to } : w)) });
  /** A progress line from the backend: a new one, or the result of one already shown. */
  const show = (step: Step) => put([...steps().slice(0, step.n), step]);
  set({ works: [...chat.works, { id, lane, steps: [] }] });
  return {
    steps,
    show,
    begin: (text: string) => show({ n: steps().length, text, result: null }),
    result: (text: string, n = steps().length - 1) => put(steps().map((s) => (s.n === n ? { ...s, result: text } : s))),
    /** An answer, together with the progress lines that led to it. */
    reply: (m: Omit<Message, 'id' | 'from'>) => add({ ...m, from: 'agent', steps: steps(), seconds: (Date.now() - began) / 1000 }),
    end: () => set({ works: chat.works.filter((w) => w.id !== id) }),
  };
}
type Doing = ReturnType<typeof start>;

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
  if (busy('ask') || !text.trim()) return;
  add({ from: 'you', text: text.trim() });
  await find(text.trim());
}

/** A question changes nothing, so after a passing problem it is simply asked again. */
async function find(text: string) {
  const work = start('ask');
  try {
    const answer = await again(() => askLive(text, work.show), [1500, 4000], canRetry, (n, of) => work.begin(say('again', { n: String(n), of: String(of) })));
    language = answer.language;
    work.reply({ text: answer.answer, answer, actions: answer.actions });
  } catch (e) {
    sorry(work, e, { kind: 'ask', label: '', method: 'POST', path: '/ask/live', body: { text } });
  } finally {
    work.end();
  }
}

/** What went wrong in simple words, with a button to try again when that can help. */
function sorry(work: Doing, e: unknown, action?: AskAction, more: AskAction[] = []) {
  if (!(e instanceof ApiError)) console.error(e);
  work.reply({ tone: 'warn', text: explain(e, language), actions: [...(action && canRetry(e) ? [retryButton(action)] : []), ...more] });
}

/** What is said after a button is pressed: English, Hindi and Hinglish, like the answers of the backend. */
const SAY = {
  starting: ['Starting the {load} test in its own box', '{load} टेस्ट को उसके अपने डिब्बे में शुरू कर रहा हूँ', '{load} test ko uske apne dibbe mein shuru kar raha hoon'],
  fixing: ['Measuring the {load} test and choosing a safe fix', '{load} टेस्ट को माप रहा हूँ और सुरक्षित फिक्स चुन रहा हूँ', '{load} test ko maap raha hoon aur safe fix chun raha hoon'],
  chosen: ['{who}. Passed the safety check', '{who}। सुरक्षा जाँच में पास', '{who}. Safety check mein pass'],
  applying: ['Setting new limits on the {load} test', '{load} टेस्ट पर नई सीमाएँ लगा रहा हूँ', '{load} test par nayi limits laga raha hoon'],
  measuring: ['Measuring the {load} test again to see if its stress fell', '{load} टेस्ट को फिर से माप रहा हूँ कि उसका स्ट्रेस घटा या नहीं', '{load} test ko phir se maap raha hoon ki uska stress ghata ya nahi'],
  stress: ['Stress: {path}', 'स्ट्रेस: {path}', 'Stress: {path}'],
  steps: ['{n} steps, {s} seconds', '{n} कदम, {s} सेकंड', '{n} steps, {s} second'],
  undoing: ['Putting the old settings back', 'पुरानी सेटिंग वापस ला रहा हूँ', 'Purani settings wapas la raha hoon'],
  stopping: ['Stopping the {load} test', '{load} टेस्ट रोक रहा हूँ', '{load} test rok raha hoon'],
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
  dockerStart: ['Getting Docker ready. Installing it can take several minutes. If your computer asks for permission, please accept. You can keep asking meanwhile', 'Docker तैयार कर रहा हूँ। इंस्टॉल होने में कई मिनट लग सकते हैं। कंप्यूटर अनुमति माँगे, तो स्वीकार कीजिए। तब तक आप और सवाल पूछ सकते हैं', 'Docker ready kar raha hoon. Install hone mein kai minute lag sakte hain. Computer permission maange to accept kijiye. Tab tak aap aur sawaal pooch sakte hain'],
  dockerReady: ['Docker is ready', 'Docker तैयार है', 'Docker ready hai'],
  dockerLater: ['Docker is installed, but it is not ready yet. Look for its window and accept its terms. If it asks you to restart the computer, do that and open this app again. Then press Try again.', 'Docker इंस्टॉल है, पर अभी तैयार नहीं है। उसकी विंडो देखिए और शर्तें स्वीकार कीजिए। वह कंप्यूटर दोबारा चालू करने को कहे, तो वैसा करके यह ऐप फिर खोलिए। फिर "फिर कोशिश करें" दबाइए।', 'Docker install hai, par abhi ready nahi hai. Uski window dekhiye aur terms accept kijiye. Wo computer restart karne ko kahe, to restart karke yeh app phir kholiye. Phir "Phir try karein" dabaiye.'],
  dockerRestart: ['Everything is installed. Windows has to restart once before tests and fixes can work. Save your work and restart. This app then opens by itself, and you can ask for the test again.', 'सब कुछ इंस्टॉल हो गया है। टेस्ट और फिक्स से पहले Windows को एक बार रीस्टार्ट करना होगा। अपना काम सेव करके रीस्टार्ट कीजिए। फिर यह ऐप अपने आप खुलेगा और आप टेस्ट दोबारा माँग सकते हैं।', 'Sab kuch install ho gaya hai. Tests aur fixes se pehle Windows ko ek baar restart karna hoga. Apna kaam save karke restart kijiye. Phir yeh app apne aap khulega aur aap test dobara maang sakte hain.'],
  dockerRefused: ['Windows did not add the part that Docker needs. Press Try again and choose Yes when Windows asks. On a company or college computer, its IT team may have to allow it. Everything else works without it.', 'Docker को जो हिस्सा चाहिए, वह Windows ने नहीं जोड़ा। "फिर कोशिश करें" दबाइए और Windows पूछे तो Yes चुनिए। कंपनी या कॉलेज के कंप्यूटर पर IT टीम की अनुमति लग सकती है। बाकी सब इसके बिना चलता है।', 'Docker ko jo hissa chahiye, wo Windows ne add nahi kiya. "Phir try karein" dabaiye aur Windows pooche to Yes chuniye. Company ya college ke computer par IT team ki permission lag sakti hai. Baaki sab iske bina chalta hai.'],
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

const LOADS: Record<string, [string, string, string]> = {
  cpu: ['CPU', 'सीपीयू', 'CPU'],
  memory: ['memory', 'मेमोरी', 'memory'],
  disk: ['disk', 'डिस्क', 'disk'],
  network: ['network', 'नेटवर्क', 'network'],
  bursty: ['stop-and-go CPU', 'रुक-रुक कर चलने वाला सीपीयू', 'stop-and-go CPU'],
  stress: ['mixed', 'मिला-जुला', 'mixed'],
};
/** The name of the test a button is about, so that a progress line can say which one it is working on. */
async function loadOf(action: AskAction) {
  let kind = action.body?.kind;
  if (action.kind === 'fix' || action.kind === 'stop') {
    const box = String(action.body?.container ?? action.path.split('/').at(-1));
    const { workloads } = await call<{ workloads: { container?: string; kind?: string }[] }>('GET', '/workloads', undefined, 5000, true).catch(() => ({ workloads: [] }));
    kind = workloads.find((w) => w.container === box)?.kind;
  }
  return LOADS[String(kind)]?.[Math.max(0, LANGUAGES.indexOf(language))] ?? '';
}
/** A line without the name of the test has a gap: close it. */
const doing = (key: keyof typeof SAY, load: string) => say(key, { load }).replace(/ {2,}/g, ' ').trim();

const WAIT = { start: 'starting', fix: 'fixing', undo: 'undoing', stop: 'stopping', ask: 'again', docker: 'dockerStart' } as const;

/** Waits for the fix; the line in the chart is drawn when the new limits are on and measuring starts. */
async function finished(id: string, { begin, result }: Doing, load = ''): Promise<Job<Record<string, any>>> {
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
      begin(doing('measuring', load));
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
  if (busy(laneOf(action))) return;
  // the question this button answers: by the time the work is done, the person may have asked other things
  const question = chat.messages.filter((m) => m.from === 'you' && m.id < messageId).at(-1)?.text;
  set({ messages: chat.messages.map((m) => (m.id === messageId ? { ...m, used: true } : m)) });
  if (action.kind === 'ask') return find(String(action.body?.text));
  let goOn: string | undefined;
  const work = start(laneOf(action));
  const { begin, result, reply } = work;
  const load = await loadOf(action);
  begin(doing(WAIT[action.kind], load));
  // only the first test has to wait for its box, so this is said only when it really takes long
  const slow = action.kind === 'start' ? setTimeout(() => begin(say('stillStarting')), 12000) : undefined;
  try {
    // with Docker off nothing was started or changed, so it is safe to press again for the person while Docker starts
    const before = action.kind === 'start' ? await boxes().catch(() => []) : [];
    const r = await again(
      () => call<Record<string, any>>(action.method, action.path, action.body ?? undefined, 600000, true).finally(() => clearTimeout(slow)),
      [4000, 6000, 8000, 10000],
      (e) => (e as ApiError).code === 'docker_unavailable' && reasonOf(e) === 'not_running',
      (n, of) => begin(say('dockerWait', { n: String(n), of: String(of) })),
    ).catch((e) => {
      if (action.kind !== 'start' || (e as ApiError).code !== 'gateway') throw e;
      begin(say('stillStarting'));
      return appears(before, e);
    });
    if (action.kind === 'docker') {
      const got = (await finished(r.job_id, work)).result;
      if (got?.restart) return reply({ text: say('dockerRestart') });
      if (got?.refused) return reply({ tone: 'warn', text: say('dockerRefused'), actions: [retryButton(action)] });
      if (!got?.ready) return reply({ tone: 'warn', text: say(got?.installed ? 'dockerLater' : 'dockerFailed'), actions: [retryButton(action)] });
      result(say('dockerReady'));
      goOn = question;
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
    } else await fix(action, r, work, load);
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
    else sorry(work, e, action);
  } finally {
    work.end();
  }
  if (!goOn) return;
  while (busy('ask')) await pause(300);
  await find(goOn); // Docker is ready now: carry on with what the person asked for
}

const SOURCES: Record<string, string> = { member1: 'Optimiser 1 (learned action)', member2: 'Optimiser 2 (searched settings)', search: 'Optimiser 2 (new search for this stress)' };

async function fix(action: AskAction, started: Record<string, any>, work: Doing, load: string) {
  const { begin, result, reply } = work;
  const box = String(action.body?.container);
  watchBox(box);
  const limits = (names: string[]) => names.map((k) => `${label(k.replace('_cap', ''))} ${k.endsWith('_cap') ? pct(started.settings[k]) : num(started.settings[k], k === 'workers' ? 0 : 2)}`).join(', ');
  const who = String(started.source).split(',')[0];
  result(say('chosen', { who: SOURCES[who] ?? cap(who) }));
  begin(doing('applying', load));
  const applying = work.steps().length - 1;
  let job: Job<Record<string, any>>;
  try {
    job = await finished(started.job_id, work, load);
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
