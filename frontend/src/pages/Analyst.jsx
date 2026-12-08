import { useEffect, useRef, useState } from 'react'
import { ArrowRight, CalendarDays, Check, CircleDot, CornerDownLeft, Goal, House, Radar, Lock, Sparkles, Trophy, Users } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useResource } from '../hooks/useResource'
import Answer from '../components/analyst/Answer'
import { Loading, Notice, Stat, StatLoading } from '../components/common/UI'
import { api, scoped } from '../services/api'

const suggestions = [
  [Goal, 'Which five teams scored the most goals?'],
  [House, 'Which teams have the strongest home record?'],
  [Radar, 'Which teams have the highest shot conversion rate?'],
  [CircleDot, 'Which team is the best?'],
]
const generic = [[Goal, 'Summarize the numeric columns.'], [Users, 'Which columns have missing values?'], [Radar, 'Show a breakdown of the most common categories.']]

export default function Analyst({ dataset, overview, health, history, setHistory, chooseDataset }) {
  const { state, key } = useLocation()
  const navigate = useNavigate()
  const [value, setValue] = useState('')
  const [pending, setPending] = useState(false)
  const request = useRef(null)
  const locationUsed = useRef(null)
  const active = useRef(false)
  const activity = useRef(null)
  const teamList = useResource(dataset?.football ? scoped('/analytics/teams', dataset.id, overview.data?.seasons[0], overview.data?.competitions?.[0]) : null)
  const availableTeams = teamList.data?.teams ?? []
  const preferred = ['Arsenal', 'Liverpool'].filter(team => availableTeams.includes(team))
  const [first, second] = [...new Set([...preferred, ...availableTeams])]
  const prompts = dataset?.football ? [
    ...suggestions,
    ...(first && second ? [[Users, `Compare ${first} and ${second} by shots on target per match.`]] : []),
    ...(first ? [[Trophy, `Show ${first}’s cumulative points throughout the season.`]] : []),
  ] : generic

  useEffect(() => {
    if (pending) activity.current?.scrollIntoView({ block: 'start' })
  }, [pending])

  async function ask(question, clarification = '', context = null) {
    if (!dataset || !question.trim() || active.current) return
    active.current = true
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setValue('')
    const turn = { question: question.trim(), clarification, analysisContext: context }
    setHistory(current => [...current, turn])
    try {
      const conversation = history.filter(item => item.result && ['query', 'clarification'].includes(item.result.status))
        .slice(-6).map(item => ({ dataset_id: dataset.id, question: item.question, clarification: item.clarification, answer: item.result.answer }))
      const result = await api('/agent/ask', {
        body: { question: turn.question, clarification, dataset_id: dataset.id, history: conversation, analysis_context: context }, signal: controller.signal,
      })
      setHistory(current => current.map(item => item === turn ? { ...item, result } : item))
    } catch (error) {
      if (!controller.signal.aborted) setHistory(current => current.map(item => item === turn
        ? { ...item, result: { status: 'error', answer: error.message } } : item))
    } finally {
      if (!controller.signal.aborted) {
        active.current = false
        setPending(false)
      }
    }
  }

  useEffect(() => () => {
    const interrupted = active.current
    request.current?.abort()
    active.current = false
    if (interrupted) setHistory(current => current.filter(item => item.result))
  }, [setHistory])

  useEffect(() => {
    if (!state?.question || state.dataset !== dataset?.id || locationUsed.current === key) return
    const dispatch = window.setTimeout(() => {
      locationUsed.current = key
      navigate('/', { replace: true, state: null })
      void ask(state.question, '', state.analysisContext || null)
    }, 0)
    return () => window.clearTimeout(dispatch)
  }, [dataset?.id, key, state, navigate])

  const welcome = history.length === 0
  const currentStep = dataset ? 2 : 1
  const guide = [
    ['Load data', <><Link to="/data">Upload a CSV</Link> or select sample data or an imported dataset from the top-right menu when available.</>],
    ['Ask a question', 'Type below or tap an example question.'],
    ['See the answer', 'Get simple stats and charts in seconds.'],
  ]

  return <>
    {welcome ? <>
      <section className="welcome" aria-label="Welcome">
        <div>
          <h1>Hey there! Ready to explore football?</h1>
          <p>Ask any question in plain English and get clear, friendly answers about goals, players, and teams.</p>
        </div>
        <div className="welcome-art" aria-hidden="true">
          <svg viewBox="0 0 320 180">
            <rect x="6" y="6" width="308" height="168" rx="6" fill="#22C55E" stroke="#FFFFFF" strokeWidth="3.5"/>
            <line x1="160" y1="6" x2="160" y2="174" stroke="#FFFFFF" strokeWidth="3.5"/>
            <circle cx="160" cy="90" r="28" fill="none" stroke="#FFFFFF" strokeWidth="3.5"/>
            <circle cx="160" cy="90" r="4" fill="#FFFFFF"/>
            <rect x="6" y="42" width="48" height="96" fill="none" stroke="#FFFFFF" strokeWidth="3.5"/>
            <rect x="6" y="66" width="18" height="48" fill="none" stroke="#FFFFFF" strokeWidth="3.5"/>
            <rect x="266" y="42" width="48" height="96" fill="none" stroke="#FFFFFF" strokeWidth="3.5"/>
            <rect x="296" y="66" width="18" height="48" fill="none" stroke="#FFFFFF" strokeWidth="3.5"/>
            <path d="M 6 18 A 12 12 0 0 0 18 6 M 302 6 A 12 12 0 0 0 314 18 M 6 162 A 12 12 0 0 1 18 174 M 302 174 A 12 12 0 0 1 314 162" fill="none" stroke="#FFFFFF" strokeWidth="3"/>
          </svg>
        </div>
      </section>
      <ol className="steps" aria-label="Quick start guide">
        {guide.map(([title, text], i) => <li key={title} className={currentStep === i + 1 ? 'step current' : 'step'}>
          <span className="step-num">{i + 1 < currentStep ? <Check size={18} aria-label="Done"/> : i + 1}</span>
          <div><h3>{title}</h3><p>{text}</p></div>
        </li>)}
      </ol>
    </> : <h1 className="sr-only">Ask AI</h1>}
    {dataset && (overview.loading ? <StatLoading count={dataset.football ? 3 : 1}/> : overview.error ? <Notice error>{overview.error}</Notice> :
        <div className={dataset.football ? 'stat-grid three' : 'stat-grid'}>
          <Stat title={dataset.football ? 'Teams' : 'Records'} icon={Users} value={overview.data?.teams ?? overview.data?.input_rows} detail={dataset.football ? 'Unique clubs' : 'Imported CSV rows'}/>
          {dataset.football && <><Stat title="Completed matches" icon={Goal} value={overview.data?.matches} detail="Played fixtures"/>
          <Stat title="Season coverage" icon={CalendarDays} value={overview.data?.seasons.join(', ') || null} detail="In the selected dataset"/></>}
        </div>)}
    {history.length > 0 && <section className="conversation" aria-label="Conversation" aria-live="polite">{history.map((turn, i) =>
      <div className="turn" key={i} ref={i === history.length - 1 ? activity : null}>
        <div className="question">{turn.question}{turn.clarification && <span>{turn.clarification}</span>}</div>
        <Answer result={turn.result} clarify={option => ask(turn.question, option, turn.analysisContext)} pending={pending} question={turn.question}
          switchDataset={id => { chooseDataset(id); navigate('/', { state: { dataset: id, question: turn.question } }) }}/>
      </div>)}
      {pending && <Loading>Analyzing your question…</Loading>}
    </section>}
    <section className="panel composer">
      <div><h2>Ask a question</h2><p className="composer-sub">No stats knowledge needed — just ask like you would ask a friend.</p></div>
      <form onSubmit={event => { event.preventDefault(); ask(value) }}>
        <div className="compose-input">
          <textarea rows={3} maxLength={1400} aria-label="Ask a football question" value={value}
            placeholder={dataset?.football ? 'Try asking: Which five teams scored the most goals?' : 'Ask a question about the selected dataset…'}
            onChange={event => setValue(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); ask(value) } }}/>
          <div className="compose-bar">
            <div className="compose-notes">
              <span><Lock size={15}/> Read-only &amp; safe</span>
              <span><CornerDownLeft size={15}/> Enter to send</span>
            </div>
            <button className="send" disabled={!dataset || !value.trim() || pending}><Sparkles size={19}/> Ask PitchIQ</button>
          </div>
        </div>
      </form>
      {health?.gemini_configured === false && <p className="config-note">Set GEMINI_API_KEY in backend/.env to enable AI.</p>}
      {dataset && <div className="suggestion-section"><h2>Not sure what to ask? Try one of these:</h2><div className="suggestions">{prompts.map(([, question]) =>
        <button type="button" className="suggestion" key={question} disabled={!dataset || pending} onClick={() => ask(question)}><span>{question}</span><ArrowRight size={19}/></button>)}</div>
      </div>}
    </section>
  </>
}
