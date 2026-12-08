import { useEffect, useRef, useState } from 'react'
import { ArrowDownRight, ArrowUp, CalendarDays, CircleDot, CornerDownLeft, Goal, House, Radar, ShieldCheck, Sparkles, Trophy, Users } from 'lucide-react'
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

export default function Analyst({ dataset, overview, health, history, setHistory }) {
  const { state, key } = useLocation()
  const navigate = useNavigate()
  const [value, setValue] = useState('')
  const [pending, setPending] = useState(false)
  const request = useRef(null)
  const locationUsed = useRef(null)
  const active = useRef(false)
  const activity = useRef(null)
  const teamList = useResource(dataset?.football ? scoped('/analytics/teams', dataset.id, overview.data?.seasons[0]) : null)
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

  return <>
    <section className="hero">
      <div className="hero-copy"><div className="eyebrow"><Sparkles size={14}/> Ask football. Get evidence.</div>
        <h1>Your football<br className="hero-break"/> analyst<span>.</span></h1>
        <p>Ask questions. Discover patterns. Understand the game.</p></div>
      <div className="pitch" aria-hidden="true"><i/><b/><em/></div>
    </section>
    {!dataset ? <Notice>Load the Premier League season or <Link to="/data">upload a CSV in Data Hub</Link> to start exploring.</Notice>
      : overview.loading ? <StatLoading count={dataset.football ? 3 : 1}/> : overview.error ? <Notice error>{overview.error}</Notice> :
        <div className={dataset.football ? 'stat-grid three' : 'stat-grid'}>
          <Stat title={dataset.football ? 'Teams' : 'Records'} icon={Users} value={overview.data?.teams ?? overview.data?.input_rows} detail={dataset.football ? 'Unique clubs' : 'Imported CSV rows'}/>
          {dataset.football && <><Stat title="Completed matches" icon={Goal} value={overview.data?.matches} detail="Played fixtures"/>
          <Stat title="Season coverage" icon={CalendarDays} value={overview.data?.seasons.join(', ') || null} detail="In the selected dataset"/></>}
        </div>}
    {history.length > 0 && <section className="conversation" aria-label="Conversation" aria-live="polite">{history.map((turn, i) =>
      <div className="turn" key={i} ref={i === history.length - 1 ? activity : null}>
        <div className="question">{turn.question}{turn.clarification && <span>{turn.clarification}</span>}</div>
        <Answer result={turn.result} clarify={option => ask(turn.question, option, turn.analysisContext)} pending={pending} question={turn.question}/>
      </div>)}
      {pending && <Loading>Analyzing your question…</Loading>}
    </section>}
    <section className="panel composer">
      <h2>Ask a question</h2>
      <form onSubmit={event => { event.preventDefault(); ask(value) }}>
        <div className="compose-input"><Sparkles size={20}/><textarea rows={2} maxLength={1400} aria-label="Ask a data question" value={value}
          placeholder={dataset?.football ? 'Ask anything about the selected season…' : 'Ask a question about the selected dataset…'}
          onChange={event => setValue(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); ask(value) } }}/>
          <button className="send" disabled={!dataset || !value.trim() || pending} aria-label="Send question"><ArrowUp size={21}/></button></div>
      </form>
      <div className="composer-foot"><span><ShieldCheck size={15}/> Read-only queries</span><span><CornerDownLeft size={14}/> Enter to send</span></div>
      {health?.gemini_configured === false && <p className="muted config-note">Set GEMINI_API_KEY in backend/.env to enable the Analyst.</p>}
    </section>
    {dataset && <section className="suggestion-section"><h2>Suggested questions</h2><div className="suggestions">{prompts.map(([Icon, question]) =>
      <button className="suggestion" key={question} disabled={!dataset || pending} onClick={() => ask(question)}><Icon size={17}/><span>{question}</span><ArrowDownRight size={16}/></button>)}</div>
    </section>}
  </>
}
