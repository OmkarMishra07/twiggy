import { FoodOptions, type Options } from './FoodOptions'
import Markdown from 'react-markdown'

export type Cart = {
  items: { restaurant_name?: string; id: string; name: string; quantity: number; price: number }[]
  total: number
  eta_minutes: number
  budget: number
}

export type Order = Cart & { id: string; status: string; address: string; placed_at: number }
export type Message = {
  role: 'user' | 'genie'
  text: string
  weather?: boolean
  options?: Options
  receipt?: Cart | Order
}

const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const placedTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})

function Receipt({ cart }: { cart: Cart | Order }) {
  const order = 'id' in cart ? cart : undefined
  return <section className="receipt" aria-label={order ? 'Order receipt' : 'Order preview'}>
    <div className="ticket-head">
      <strong>{order ? 'Order receipt' : 'Review order'}</strong>
      <small>{order ? '#' + order.id.slice(0, 8).toUpperCase() : 'Preview'}</small>
    </div>
    <strong>{cart.items[0]?.restaurant_name}</strong>
    {order && <p className="ticket-meta">Placed on {placedTime.format(order.placed_at * 1000)} IST</p>}
    <ul>
      {cart.items.map(item => <li key={item.id}>
        <div><strong>{item.name}</strong><small>{item.quantity} × {rupees.format(item.price)}</small></div>
        <span>{rupees.format(item.quantity * item.price)}</span>
      </li>)}
    </ul>
    <div className="ticket-total"><strong>Total</strong><strong>{rupees.format(cart.total)}</strong></div>
    <p className="ticket-meta">Estimated delivery · {cart.eta_minutes} min</p>
    {order?.address && <p className="ticket-meta">Deliver to {order.address}</p>}
    {!order && <p className="ticket-prompt">Say <strong>yes</strong> or select <strong>Confirm order</strong> to continue.</p>}
  </section>
}

export function ChatMessage({ message, choose }: { message: Message; choose?: (id: string, label: string) => void }) {
  const genie = message.role === 'genie'
  return <article className={'chat-row ' + message.role}>
    <div className="chat-avatar" aria-hidden="true">
      {genie ? '✳' : <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <circle cx="12" cy="8" r="4" /><path d="M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2" />
      </svg>}
    </div>
    <div className="message">
      <div className="speaker">{genie ? 'Genie' : 'You'}</div>
      {message.options ? <FoodOptions options={message.options} choose={choose} /> : message.receipt ? <Receipt cart={message.receipt} /> : genie ?
        <div className="reply-body">
          <Markdown skipHtml unwrapDisallowed allowedElements={['p', 'strong', 'em', 'ul', 'ol', 'li', 'br', 'code', 'blockquote', 'h1', 'h2', 'h3']}>
            {message.text}
          </Markdown>
        </div> : <p>{message.text}</p>}
      {message.weather && <a className="text-xs underline" href="https://open-meteo.com/" target="_blank" rel="noreferrer">Weather by Open-Meteo</a>}
    </div>
  </article>
}
