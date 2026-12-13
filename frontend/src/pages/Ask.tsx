import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Bot, Check, ChevronDown, Languages, LoaderCircle, Send, Trash2 } from 'lucide-react';
import clsx from 'clsx';
import { useAskStatus, useDemoMode, useOverview, useWorkloads } from '../api/hooks';
import { ApiError, call } from '../api/client';
import type { Resource, Step, Stress } from '../api/types';
import { ask, busy, clearChat, laneOf, run, stepsLine, useChat, watchBox, type Lane, type Message, type Sample } from '../lib/chat';
import { num, stressColor } from '../lib/format';
import { explain, pause } from '../lib/problems';
import { Badge, Bar, Callout, Card, PageHead, Provenance } from '../components/ui';

const FIRST = ['Why is my laptop slow?', 'What is using my memory?', 'Start a CPU test', 'मेरा लैपटॉप धीमा क्यों है?'];
const KEEP_MS = 180000;

export default function Ask() {
  const chat = useChat();
  const asking = busy('ask', chat.works);
  const demo = useDemoMode();
  const status = useAskStatus();
  const [text, setText] = useState('');
  const [params, setParams] = useSearchParams();
  const end = useRef<HTMLDivElement>(null);
  const translator = status.data?.translator;

  // a question typed on the Overview page arrives as ?q=
  const q = params.get('q');
  useEffect(() => {
    if (q) {
      setParams({}, { replace: true });
      void ask(q);
    }
  }, [q, setParams]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' });
  }, [chat.messages.length, chat.works]);

  return (
    <>
      <PageHead
        title="Ask in plain words"
        sub="Type what you notice. You get a simple answer from live readings, and you can start a safe test and watch it being fixed."
        actions={
          translator && (
            <Badge tone={translator.available ? 'ok' : 'neutral'} title={translator.available ? `${translator.model} runs on this computer and only helps with wording` : `More languages: ${translator.note}`}>
              <Languages size={13} aria-hidden /> {translator.available ? `English, Hindi and more` : 'English and Hindi'}
            </Badge>
          )
        }
      />
      <div className="split">
        <section className="card chat" aria-label="Conversation">
          <div className="chat-log" aria-live="polite">
            {chat.messages.length === 0 && (
              <div className="chat-empty">
                <Bot size={30} aria-hidden />
                <h2>What would you like to know?</h2>
                <p>I only look at this computer. Nothing changes until you press a button.</p>
                <div className="chips">
                  {FIRST.map((x) => (
                    <button key={x} className="chip" disabled={demo || asking} onClick={() => void ask(x)}>
                      {x}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {chat.messages.map((m) => (
              <Bubble key={m.id} m={m} blocked={(lane) => busy(lane, chat.works)} />
            ))}
            {chat.works.map((w) => (
              <Progress key={w.id} steps={w.steps} running />
            ))}
            <div ref={end} />
          </div>
          {demo && (
            <div style={{ padding: '0 16px 12px' }}>
              <Callout tone="warn">The program is not answering. Check that the window where you started it is still open. This page connects again by itself.</Callout>
            </div>
          )}
          <form
            className="chat-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (asking) return;
              void ask(text);
              setText('');
            }}
          >
            <label htmlFor="question" className="sr-only">
              Your question
            </label>
            <input
              id="question"
              className="input"
              placeholder="For example: why is my laptop slow?"
              autoComplete="off"
              maxLength={500}
              value={text}
              onChange={(e) => setText(e.target.value)}
              disabled={demo}
            />
            <button className="btn primary" type="submit" disabled={demo || !text.trim() || asking}>
              <Send size={15} aria-hidden /> Ask
            </button>
            {chat.messages.length > 0 && (
              <button className="btn icon ghost" type="button" aria-label="Clear the conversation" title="Clear the conversation" onClick={clearChat} disabled={chat.works.length > 0}>
                <Trash2 size={16} />
              </button>
            )}
          </form>
        </section>
        <div className="stack">
          <TestBox key={chat.box ?? 'none'} />
          <ThisComputer />
        </div>
      </div>
    </>
  );
}

function Bubble({ m, blocked }: { m: Message; blocked: (lane: Lane) => boolean }) {
  const [english, setEnglish] = useState(false);
  const a = m.answer;
  return (
    <>
      {(m.steps?.length ?? 0) > 1 && <Progress steps={m.steps!} title={stepsLine(m)} />}
    <div className={clsx('bubble', m.from, m.tone)}>
      <div>{english && a?.answer_english ? a.answer_english : m.text}</div>
      {!!a?.facts.length && (
        <dl className="facts">
          {a.facts.map((f) => (
            <div key={f.label}>
              <dt>{f.label}</dt>
              <dd>{f.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {!!m.actions?.length && !m.used && (
        <div className="row" style={{ marginTop: 10 }}>
          {m.actions.map((x) => (
            <button key={x.label} className={clsx('btn sm', (x.kind === 'fix' || x.kind === 'start') && 'primary')} disabled={blocked(laneOf(x))} onClick={() => void run(x, m.id)}>
              {x.label}
            </button>
          ))}
        </div>
      )}
      {!!a?.examples.length && (
        <div className="chips" style={{ justifyContent: 'flex-start' }}>
          {a.examples.map((x) => (
            <button key={x} className="chip" disabled={blocked('ask')} onClick={() => void ask(x)}>
              {x}
            </button>
          ))}
        </div>
      )}
      {a?.answer_english && (
        <button className="link-btn" onClick={() => setEnglish(!english)}>
          {english ? `Show in ${a.language}` : 'Show the English original'}
        </button>
      )}
    </div>
    </>
  );
}

/** What is being done right now, in one line. Press it to see every step and what came out of it. */
function Progress({ steps, title, running = false }: { steps: Step[]; title?: string; running?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="work">
      <button className="work-line" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className={clsx(running && 'shimmer')}>{running ? steps.at(-1)?.text ?? '…' : title}</span>
        <ChevronDown size={14} aria-hidden style={{ transform: open ? 'rotate(180deg)' : undefined }} />
      </button>
      {open && (
        <ol>
          {steps.map((s, i) => (
            <li key={s.n}>
              {running && i === steps.length - 1 && !s.result ? <LoaderCircle size={13} className="spin" aria-hidden /> : <Check size={13} aria-hidden />}
              <div>
                {s.text}
                {s.result && <div className="muted">{s.result}</div>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

const ROWS: [Resource, string][] = [
  ['cpu', 'CPU'],
  ['memory', 'Memory'],
  ['disk', 'Disk'],
  ['network', 'Network'],
];

function ThisComputer() {
  const { data } = useOverview();
  const s = data?.stress;
  return (
    <Card title="This computer, live" sub="How hard each part is working. Past the line is high." right={<Provenance kind="measured" />}>
      <div className="stack" style={{ gap: 10 }}>
        {ROWS.map(([r, name]) => (
          <div className="live-row" key={r}>
            <span>{name}</span>
            <Bar value={s?.[r] ?? 0} threshold={0.3} color={stressColor(s?.[r] ?? 0)} />
            <span className="mono">{num(s?.[r], 2)}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}

/** Stress of the running test container every few seconds, so a fix can be seen working. */
function TestBox() {
  const { box, marks } = useChat();
  const demo = useDemoMode();
  const workloads = useWorkloads();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [lost, setLost] = useState(false);
  const running = workloads.data?.workloads.find((w) => String(w.status ?? '').toLowerCase().startsWith('up'))?.container;

  useEffect(() => {
    if (!box && running) watchBox(running);
  }, [box, running]);

  useEffect(() => {
    if (!box || demo) return;
    let live = true;
    (async () => {
      while (live) {
        try {
          const s = await call<Stress>('GET', `/workloads/${box}/stress`, undefined, 30000, true);
          if (!live) return;
          setLost(false);
          setSamples((old) => [...old.filter((x) => x.t > Date.now() - KEEP_MS), { t: Date.now(), stress: s.worst }]);
        } catch (e) {
          const code = (e as ApiError).code;
          if (code === 'not_found' || code === 'docker_unavailable') {
            if (live) watchBox(null);
            return;
          }
          if (live) setLost(true);
        }
        await pause(1000);
      }
    })();
    return () => {
      live = false;
    };
  }, [box, demo]);

  const now = samples.at(-1)?.stress;
  return (
    <Card
      title="Test box, live"
      sub={box && lost ? 'Lost contact with the program. Trying again…' : box ? 'Stress of the running test. Below the dashed line is healthy.' : 'Start a test and its stress appears here.'}
      right={now != null && <span className="mono" style={{ fontSize: 20, fontWeight: 600, color: stressColor(now) }}>{num(now, 2)}</span>}
    >
      <div style={{ height: 200 }} role="img" aria-label={now == null ? 'No test is running' : `Stress now ${num(now, 2)}`}>
        {box ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={samples} margin={{ top: 16, right: 12, bottom: 0, left: -18 }}>
              <XAxis
                dataKey="t"
                type="number"
                domain={['dataMin', 'dataMax']}
                tickFormatter={(t: number) => new Date(t).toLocaleTimeString('en-IN', { minute: '2-digit', second: '2-digit' })}
                minTickGap={40}
                tickLine={false}
                axisLine={false}
              />
              <YAxis domain={[0, 1]} ticks={[0, 0.3, 0.6, 1]} tickLine={false} axisLine={false} />
              <Tooltip
                content={({ active, payload }) =>
                  active && payload?.length ? <div className="chart-tip">Stress {num(Number(payload[0].value), 2)}</div> : null
                }
              />
              <ReferenceLine y={0.3} stroke="var(--warn)" strokeDasharray="4 4" />
              {marks
                .filter((m) => samples.length > 0 && m.t >= samples[0].t)
                .map((m) => (
                  <ReferenceLine key={m.t} x={m.t} stroke="var(--brand)" label={{ value: m.text, position: 'top', fill: 'var(--brand)', fontSize: 12 }} />
                ))}
              <Line dataKey="stress" stroke="var(--chart-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="empty" style={{ height: '100%' }}>
            {demo ? 'Waiting for the program to answer.' : workloads.error ? explain(workloads.error) : 'No test is running.'}
          </div>
        )}
      </div>
    </Card>
  );
}
