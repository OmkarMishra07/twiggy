import type { Options } from './FoodOptions'
import { ChatMessage, type Cart, type Order, type Message } from './ChatMessage'
import { useVoice } from './Voice'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

const cities = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const diets = ['veg', 'jain', 'eggetarian', 'nonveg']
const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const stages = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
const suggestions = ['Find a spicy vegetarian meal under ₹300', 'Find Jain food nearby', 'Something mild in under 30 minutes']
const toolLabels: Record<string, string> = {
  weather: 'Checking local weather', search_restaurants: 'Searching restaurants', get_menu: 'Reading menu',
  add_to_cart: 'Updating cart', view_cart: 'Checking cart',
  preview_order: 'Preparing checkout', place_order: 'Placing order', track_order: 'Tracking order',
}

type Profile = { city: string; diet: string; address: string; allergens: string[]; budget: number; lat?: number; lng?: number }
type Trace = { name: string; phase: 'start' | 'done' | 'error' }
type Event =
  | ({ type: 'options' } & Options)
  | { type: 'reply' | 'error'; text: string }
  | { type: 'cart' | 'preview'; cart: Cart }
  | { type: 'tool'; name: string; phase: Trace['phase'] }
  | { type: 'order'; order: Order }
  | { type: 'confirm_high_total' | 'weather_source' | 'switch_cart' }

async function api(path: string, token = '', init: RequestInit = {}) {
  const response = await fetch('/api' + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Check the information you entered and try again.')
  }
  return response
}

async function readEvents(response: Response, onEvent: (event: Event) => void) {
  const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader()
  if (!reader) throw new Error('The server did not send a stream.')
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += value
      const frames = buffer.split('\n\n')
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        if (frame.startsWith('data: ')) onEvent(JSON.parse(frame.slice(6)))
      }
    }
  } finally {
    reader.releaseLock()
  }
}

function ProfileFields({ profile }: { profile?: Profile }) {
  return <>
    <div className="grid grid-cols-2 gap-3">
      <label>City<select name="city" defaultValue={profile?.city}>{cities.map(city => <option key={city}>{city}</option>)}</select></label>
      <label>Diet<select name="diet" defaultValue={profile?.diet}>{diets.map(diet => <option key={diet}>{diet}</option>)}</select></label>
    </div>
    <label>Delivery address<input name="address" defaultValue={profile?.address} placeholder="Flat, street, neighborhood" required /></label>
    <label>Allergens<input name="allergens" defaultValue={profile?.allergens.join(', ')} placeholder="e.g. peanut, dairy" /></label>
    <label>Order budget (₹)<input name="budget" type="number" min="1" max="100000" defaultValue={profile?.budget ?? 500} required /></label>
    <div className="grid grid-cols-2 gap-3">
      <label>Latitude (optional)<input name="lat" type="number" step="any" min="-90" max="90" defaultValue={profile?.lat} /></label>
      <label>Longitude (optional)<input name="lng" type="number" step="any" min="-180" max="180" defaultValue={profile?.lng} /></label>
    </div>
  </>
}

function getProfile(data: FormData): Profile {
  const get = (key: string) => String(data.get(key) ?? '').trim()
  return {
    city: get('city'), diet: get('diet'), address: get('address'),
    budget: Number(get('budget')), allergens: get('allergens').split(',').map(item => item.trim()).filter(Boolean),
    lat: get('lat') ? Number(get('lat')) : undefined, lng: get('lng') ? Number(get('lng')) : undefined,
  }
}

function Auth({ onLogin }: { onLogin: (token: string) => void }) {
  const [signup, setSignup] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const response = await api(signup ? '/auth/signup' : '/auth/login', '', {
        method: 'POST', body: JSON.stringify({
          email: data.get('email'), password: data.get('password'), ...(signup ? { profile: getProfile(data) } : {}),
        }),
      })
      onLogin((await response.json()).token)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return <main className="auth-shell">
    <section className="auth-intro">
      <div className="brand"><span className="mark">✳</span> Twiggy</div>
      <h1>What are you<br />craving?</h1>
      <p>Tell Genie what you’re in the mood for. Find a meal that fits your diet, budget, and delivery time.</p>
    </section>
    <form className="auth-form" onSubmit={submit}>
      <h2>{signup ? 'Create an account' : 'Sign in to Genie'}</h2>
      <label>Email<input name="email" type="email" autoComplete="email" required /></label>
      <label>Password<input name="password" type="password" autoComplete={signup ? 'new-password' : 'current-password'} minLength={8} required /></label>
      {signup && <ProfileFields />}
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{signup ? 'Create account' : 'Sign in'}</button>
      <button className="secondary" type="button" onClick={() => { setSignup(!signup); setError('') }}>
        {signup ? 'I already have an account' : 'Create an account'}
      </button>
    </form>
  </main>
}

function Genie({ token, onLogout }: { token: string; onLogout: () => void }) {
  const [profile, setProfile] = useState<Profile>()
  const [editing, setEditing] = useState(false)
  const [cart, setCart] = useState<Cart>()
  const [order, setOrder] = useState<Order>()
  const [messages, setMessages] = useState<Message[]>([])
  const [tools, setTools] = useState<Trace[]>([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [switchCart, setSwitchCart] = useState(false)
  const [preview, setPreview] = useState<'none' | 'ready' | 'high-total'>('none')
  const voice = useVoice()
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    api('/profile', token, { signal: controller.signal }).then(response => response.json()).then(setProfile)
      .catch(err => { if (err.name !== 'AbortError') setError(err.message) })
    api('/cart', token, { signal: controller.signal }).then(response => response.json()).then(setCart)
      .catch(err => { if (err.name !== 'AbortError') setError(err.message) })
    return () => controller.abort()
  }, [token])

  const orderId = order?.id
  useEffect(() => {
    if (!orderId) return
    const controller = new AbortController()
    api('/orders/' + orderId + '/stream', token, { signal: controller.signal })
      .then(response => readEvents(response, event => { if (event.type === 'order') setOrder(event.order) }))
      .catch(err => { if (err.name !== 'AbortError') setError(err.message) })
    return () => controller.abort()
  }, [orderId, token])

  useEffect(() => { bottom.current?.scrollIntoView({ block: 'nearest' }) }, [messages, tools, order?.status])

  async function send(text: string, label = text) {
    if (busy || voice.listening || !text.trim()) return
    setSwitchCart(false)
    setDraft('')
    setBusy(true)
    setError('')
    setPreview('none')
    setTools([])
    setMessages(previous => [...previous, { role: 'user', text: label }])
    try {
      const response = await api('/chat', token, { method: 'POST', body: JSON.stringify({ message: text }) })
      let options: Options | undefined
      let weather = false
      let receipt: Cart | Order | undefined
      await readEvents(response, event => {
        if (event.type === 'switch_cart') setSwitchCart(true)
        if (event.type === 'options') options = event
        if (event.type === 'weather_source') weather = true
        if (event.type === 'reply') {
          const reply: Message = { role: 'genie', text: event.text, weather, receipt, options }
          setMessages(previous => [...previous, reply])
          voice.readReply(event.text.replace(/\*\*/g, ''))
        }
        if (event.type === 'error') setError(event.text)
        if (event.type === 'cart' || event.type === 'preview') setCart(event.cart)
        if (event.type === 'preview') {
          receipt = event.cart
          setPreview('ready')
        }
        if (event.type === 'confirm_high_total') setPreview('high-total')
        if (event.type === 'order') {
          receipt = event.order
          setOrder(event.order)
        }
        if (event.type === 'tool') {
          setTools(previous => {
            if (event.phase === 'start') return [...previous, event]
            const pending = previous.findLastIndex(trace => trace.name === event.name && trace.phase === 'start')
            return previous.map((trace, index) => index === pending ? event : trace)
          })
        }
      })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const activeOptions = messages.findLastIndex(message => message.options || message.receipt)
  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const response = await api('/profile', token, { method: 'PUT', body: JSON.stringify(getProfile(new FormData(event.currentTarget))) })
      setProfile(await response.json())
      setCart(await (await api('/cart', token)).json())
      setEditing(false)
      setPreview('none')
      setSwitchCart(false)
      setMessages([])
      setTools([])
    } catch (err) { setError((err as Error).message) }
  }

  return <div className="app">
    <header className="topbar">
      <div className="brand"><span className="mark">✳</span> Twiggy <span className="product">Genie</span></div>
      <div className="flex items-center gap-3">
        <button className="secondary" disabled={!profile || busy} onClick={() => { setEditing(!editing); setError('') }}>{profile?.city ?? 'Profile'}</button>
        <button className="signout" onClick={onLogout}>Sign out</button>
      </div>
    </header>
    <main className="workspace">
      <section className="chat">
        <div className="transcript" aria-live="polite">
          {editing && <form className="profile-form" onSubmit={saveProfile}>
            <h2>Delivery profile</h2>
            <ProfileFields profile={profile} />
            <button className="primary">Save profile</button>
          </form>}
          {!messages.length && !editing && <div className="welcome">
            <div className="welcome-mark" aria-hidden="true">✳</div>
            <h1>What are you<br />craving?</h1>
            <p>Tell me what you’d like, when you need it, and what you want to spend.</p>
            <div className="suggestions">{suggestions.map(text => <button key={text} onClick={() => send(text)}>{text} <span aria-hidden="true">↗</span></button>)}</div>
          </div>}
          {messages.map((message, index) => <ChatMessage key={index} message={message}
            choose={index === activeOptions && !switchCart && !busy && !voice.listening && !editing
              ? (id, label) => send(id.startsWith('R') ? 'Menu ' + id : 'Choose ' + id, label) : undefined} />)}
          {switchCart && <div className="selection-actions">
            <button className="secondary" disabled={busy || voice.listening} onClick={() => send('Keep current cart')}>Keep current cart</button>
            <button className="primary" disabled={busy || voice.listening} onClick={() => send('Replace cart')}>Replace cart</button>
          </div>}
          {tools.length > 0 && <details className="trace" open={busy || undefined}>
            <summary>Tool activity · {tools.length}</summary>
            <ul>{tools.map((trace, index) => <li key={index}>{toolLabels[trace.name] ?? trace.name}<span>{trace.phase === 'start' ? 'Running' : trace.phase === 'error' ? 'Blocked' : 'Done'}</span></li>)}</ul>
          </details>}
          {error && <p className="error" role="alert">{error}</p>}
        {order && <section className="panel order-progress">
          <h2>Order tracking</h2>
          {order.status === 'CANCELLED' ? <p>Cancelled</p> : <ol className="steps">
            {stages.map((stage, index) => <li key={stage} className={index <= stages.indexOf(order.status) ? 'reached' : ''}>{stage.toLowerCase().replaceAll('_', ' ')}</li>)}
          </ol>}
        </section>}
          <div ref={bottom} />
        </div>
        <div className="voice-tools">
          <button type="button" disabled={busy || voice.listening || editing} onClick={() => send("Suggest food for today’s weather")}>Weather picks</button>
          {voice.canListen && <button type="button" disabled={busy || editing} aria-pressed={voice.listening}
            onClick={() => voice.listen(text => setDraft(previous => [previous, text].filter(Boolean).join(' ').slice(0, 3000)))}>
            {voice.listening ? 'Listening… Cancel' : 'Dictate'}
          </button>}
          {voice.canSpeak && <button type="button" aria-pressed={voice.spoken} onClick={voice.toggleSpeech}>
            Read aloud {voice.spoken ? 'on' : 'off'}
          </button>}
        </div>
        {voice.notice && <p role="status" className="px-4 text-sm">{voice.notice}</p>}
        <form className="composer" onSubmit={event => { event.preventDefault(); send(draft) }}>
          <input aria-label="Message Genie" placeholder="Message Genie" value={draft} maxLength={3000} onChange={event => setDraft(event.target.value)} />
          <button className="primary" disabled={busy || voice.listening || !draft.trim()}>{busy ? 'Working…' : 'Send ↑'}</button>
        </form>
      </section>
      <aside className="sidebar">
        <section className="panel">
          <h2>Your cart</h2>
          {cart?.items.length ? <>
            <strong>{cart.items[0]?.restaurant_name}</strong>
            <ul className="cart-items">{cart.items.map(item => <li key={item.id}><span>{item.quantity} × {item.name}</span><span>{currency.format(item.quantity * item.price)}</span></li>)}</ul>
            <div className="total"><span>Total</span><strong>{currency.format(cart.total)}</strong></div>
            <p className="muted">Estimated delivery · {cart.eta_minutes} min</p>
            <button className="primary w-full" disabled={busy || voice.listening} onClick={() => send(preview === 'none' ? 'Show my cart' : 'Yes')}>{preview === 'none' ? 'Preview order' : preview === 'ready' ? 'Confirm order' : 'Confirm high total'}</button>
          </> : <p className="muted">Your cart is empty.</p>}
        </section>

      </aside>
    </main>
  </div>
}

function App() {
  const [token, setToken] = useState(sessionStorage.getItem('twiggy-token') ?? '')
  return token ? <Genie token={token} onLogout={() => { sessionStorage.removeItem('twiggy-token'); setToken('') }} />
    : <Auth onLogin={value => { sessionStorage.setItem('twiggy-token', value); setToken(value) }} />
}

createRoot(document.getElementById('root')!).render(<App />)
