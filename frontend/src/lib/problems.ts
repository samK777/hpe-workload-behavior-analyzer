/** Every error in words a person can act on, in English, Hindi and Hinglish. The codes are listed in backend/API.md. */
import type { ApiError } from '../api/client';

type Said = [string, string, string];
export const LANGUAGES = ['English', 'Hindi', 'Hinglish'];

const PLAIN: Record<string, Said> = {
  unreachable: [
    'I lost contact with the program. Check that the window where you started it is still open. If it was closed, start it again.',
    'प्रोग्राम से संपर्क टूट गया। देखिए कि जिस विंडो में आपने उसे शुरू किया था वह खुली है या नहीं। बंद हो गई हो तो उसे फिर से शुरू कीजिए।',
    'Program se contact toot gaya. Dekhiye ki jis window mein aapne use start kiya tha wo khuli hai ya nahi. Band ho gayi ho to phir se start kijiye.',
  ],
  timeout: [
    'This is taking longer than it should. The computer may be very busy. Wait a moment and try again.',
    'इसमें ज़रूरत से ज़्यादा समय लग रहा है। कंप्यूटर शायद बहुत व्यस्त है। थोड़ा रुककर फिर कोशिश कीजिए।',
    'Isme zyada time lag raha hai. Computer shayad bahut busy hai. Thoda rukkar phir try kijiye.',
  ],
  gateway: [
    'This takes longer than the connection waits, but it may still be going on. Wait a minute, then try again.',
    'इसमें इतना समय लग रहा है कि कनेक्शन ने इंतज़ार छोड़ दिया, पर काम शायद अब भी चल रहा है। एक मिनट रुककर फिर कोशिश कीजिए।',
    'Isme itna time lag raha hai ki connection ne wait karna chhod diya, par kaam shayad ab bhi chal raha hai. Ek minute rukkar phir try kijiye.',
  ],
  internal_error: [
    'Something went wrong inside the program. Try again. If it keeps happening, close the program and start it again.',
    'प्रोग्राम के अंदर कुछ गड़बड़ हो गई। फिर से कोशिश कीजिए। बार-बार हो तो प्रोग्राम बंद करके फिर शुरू कीजिए।',
    'Program ke andar kuch gadbad ho gayi. Phir se try kijiye. Baar-baar ho to program band karke phir start kijiye.',
  ],
  database_unavailable: [
    'The place where results are saved did not answer. Check the internet connection and try again.',
    'जहाँ नतीजे सेव होते हैं वहाँ से जवाब नहीं आया। इंटरनेट देखिए और फिर कोशिश कीजिए।',
    'Jahan results save hote hain wahan se jawab nahi aaya. Internet check karke phir try kijiye.',
  ],
  collecting: [
    'I have just started and am still collecting readings. This takes about 10 seconds.',
    'मैं अभी शुरू हुआ हूँ और रीडिंग जमा कर रहा हूँ। इसमें करीब 10 सेकंड लगते हैं।',
    'Main abhi start hua hoon aur readings jama kar raha hoon. Isme kareeb 10 second lagte hain.',
  ],
  models_missing: [
    'The models are not trained yet. Close the program and start it again with start.py, which trains them.',
    'मॉडल अभी तैयार नहीं हैं। प्रोग्राम बंद करके start.py से फिर शुरू कीजिए, वह उन्हें तैयार कर देगा।',
    'Models abhi taiyaar nahi hain. Program band karke start.py se phir start kijiye, wo unhe taiyaar kar dega.',
  ],
  not_found: [
    'I cannot find that any more. It was probably stopped or removed already.',
    'वह अब नहीं मिल रहा। शायद पहले ही रोक दिया गया या हटा दिया गया है।',
    'Wo ab nahi mil raha. Shayad pehle hi rok diya gaya ya hata diya gaya hai.',
  ],
  'docker.not_installed': [
    'Tests and fixes need a free program called Docker, and it is not on this computer. Install Docker Desktop, open it and try again. Everything else works without it.',
    'टेस्ट और फिक्स के लिए Docker नाम का मुफ़्त प्रोग्राम चाहिए, जो इस कंप्यूटर पर नहीं है। Docker Desktop इंस्टॉल करके खोलिए और फिर कोशिश कीजिए। बाकी सब इसके बिना चलता है।',
    'Test aur fix ke liye Docker naam ka free program chahiye, jo is computer par nahi hai. Docker Desktop install karke kholiye aur phir try kijiye. Baaki sab iske bina chalta hai.',
  ],
  'docker.not_running': [
    'Docker is not running, and tests and fixes need it. Open Docker Desktop, wait until it says it is running, and try again.',
    'Docker चालू नहीं है, और टेस्ट और फिक्स के लिए वह चाहिए। Docker Desktop खोलिए, उसके चालू होने तक रुकिए और फिर कोशिश कीजिए।',
    'Docker chalu nahi hai, aur test aur fix ke liye wo chahiye. Docker Desktop kholiye, uske chalu hone tak rukiye aur phir try kijiye.',
  ],
  'docker.no_answer': [
    'Docker is not answering right now. It may be busy. Wait a moment and try again.',
    'Docker अभी जवाब नहीं दे रहा। शायद व्यस्त है। थोड़ा रुककर फिर कोशिश कीजिए।',
    'Docker abhi jawab nahi de raha. Shayad busy hai. Thoda rukkar phir try kijiye.',
  ],
  'docker.build_failed': [
    'The test box could not be prepared. The first time, it has to be downloaded from the internet. Check the connection and try again.',
    'टेस्ट बॉक्स तैयार नहीं हो सका। पहली बार उसे इंटरनेट से डाउनलोड करना पड़ता है। इंटरनेट देखिए और फिर कोशिश कीजिए।',
    'Test box taiyaar nahi ho saka. Pehli baar use internet se download karna padta hai. Internet check karke phir try kijiye.',
  ],
};

/** Errors that can be gone a moment later. For the others the same press would give the same answer. */
const PASSING = ['unreachable', 'timeout', 'gateway', 'internal_error', 'database_unavailable', 'collecting', 'docker_unavailable', 'conflict', 'http_error'];

export const reasonOf = (e: unknown) => (e as ApiError)?.details && ((e as ApiError).details as { reason?: string }).reason;
export const canRetry = (e: unknown) => PASSING.includes((e as ApiError)?.code ?? 'internal_error');

/** The error in simple words. An error without a text of its own keeps the sentence of the backend. */
export function explain(e: unknown, language = 'English'): string {
  const err = e as Partial<ApiError> | null;
  // no code: not an answer of the backend but a mistake in the console itself
  const said = PLAIN[!err?.code ? 'internal_error' : err.code === 'docker_unavailable' ? `docker.${reasonOf(e)}` : err.code];
  return said?.[Math.max(0, LANGUAGES.indexOf(language))] ?? err?.message ?? PLAIN.internal_error[0];
}

export const pause = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

/** Runs `work` again after a passing problem. Only for what may safely run twice. */
export async function again<T>(work: () => Promise<T>, waits: number[], when: (e: unknown) => boolean, onWait: (n: number, of: number) => void = () => {}): Promise<T> {
  for (let n = 0; ; n++) {
    try {
      return await work();
    } catch (e) {
      if (n >= waits.length || !when(e)) throw e;
      onWait(n + 2, waits.length + 1);
      await pause(waits[n]);
    }
  }
}
