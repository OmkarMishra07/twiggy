import { useState } from 'react'

type Dish = {
  id: string
  name: string
  price: number
  rating: number
  eta_minutes: number
  spice_level: number
  veg_type: string
  jain_friendly: boolean
  allergens: string[]
}

export type Options = {
  restaurants: { id: string; name: string; cuisine: string; rating: number; dishes: Dish[] }[]
  quantity: number
  summary: string
}

export function FoodOptions({ options, choose }: {
  options: Options
  choose?: (id: string, label: string) => void
}) {
  const [selected, setSelected] = useState<Dish[]>([])
  const restaurant = options.restaurants.find(group => group.dishes.some(dish => dish.id === selected[0]?.id))
  const quantity = options.quantity
  const total = selected.reduce((sum, dish) => sum + dish.price * quantity, 0)
  function toggle(dish: Dish) {
    setSelected(previous => previous.includes(dish)
      ? previous.filter(item => item !== dish)
      : [...previous, dish])
  }
  return <div className="food-options">
    <p>{options.summary}</p>
    {choose && <small>Tick multiple dishes from one restaurant. Clear your selection to switch.</small>}
    <div className="food-list">
      {options.restaurants.map(group => <section className="restaurant" key={group.id}>
        <div className="restaurant-head">
          <span className="restaurant-avatar" aria-hidden="true">{group.name.split(' ').slice(0, 2).map(word => word[0]).join('')}</span>
          <div><h3>{group.name}</h3><small>{group.cuisine}</small></div>
          <span className="rating" aria-label={'Restaurant rating ' + group.rating}>★ {group.rating.toFixed(1)}</span>
        </div>
        {group.dishes.map(dish => <button type="button" key={dish.id}
          className="dish-option" disabled={!choose || Boolean(restaurant && restaurant.id !== group.id)} aria-pressed={selected.includes(dish)}
          aria-label={dish.name + ' from ' + group.name + ', ₹' + dish.price}
          onClick={() => toggle(dish)}>
          <div className="dish-info">
            <strong>{dish.name}</strong>
            <small>★ {dish.rating.toFixed(1)} · {dish.eta_minutes} min · Spice {dish.spice_level}/5</small>
            <small>{dish.veg_type === 'nonveg' ? 'Non-veg' : dish.veg_type === 'egg' ? 'Egg' : 'Veg'}
              {dish.jain_friendly && ' · Jain-friendly'}
              {dish.allergens.length > 0 && ' · Contains ' + dish.allergens.join(', ').replaceAll('_', ' ')}</small>
          </div>
          <strong>₹{dish.price}</strong>
          <span className="tick" aria-hidden="true">{selected.includes(dish) && '✓'}</span>
        </button>)}
        {choose && !restaurant && !options.summary.startsWith('Choose dishes from ') &&
          <button className="menu-link" onClick={() => choose(group.id, 'Show menu from ' + group.name)}>View menu</button>}
      </section>)}
    </div>
    {choose && restaurant && <div className="selection-actions">
      <button type="button" className="secondary" onClick={() => setSelected([])}>Clear</button>
      <button type="button" className="primary w-full"
        onClick={() => choose(selected.map(item => item.id).join(','),
          selected.map(item => quantity + ' × ' + item.name).join(', ') + ' from ' + restaurant.name)}>
        Review {quantity * selected.length} {quantity * selected.length === 1 ? 'item' : 'items'} · ₹{total}
      </button>
    </div>}
  </div>
}
