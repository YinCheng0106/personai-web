'use strict'

const root = document.documentElement
const theme = document.querySelector('#theme')
const dark = matchMedia('(prefers-color-scheme: dark)')
function syncTheme() {
  const night = root.dataset.theme ? root.dataset.theme === 'dark' : dark.matches
  theme.setAttribute('aria-label', night ? '切換淺色外觀' : '切換深色外觀')
  theme.dataset.night = String(night)
}
theme.onclick = () => {
  root.dataset.theme = theme.dataset.night === 'true' ? 'light' : 'dark'
  syncTheme()
}
syncTheme()
dark.addEventListener('change', syncTheme)
theme.hidden = false

const stages = Array.from(document.querySelectorAll('#stages button'))
const readout = document.querySelector('#readout')
function selectStage(index) {
  stages.forEach((button, i) => button.setAttribute('aria-pressed', i === index))
  readout.textContent = (index === 4 ? '1 下' : '0 下') + '　' + stages[index].nextElementSibling.textContent
}
stages.forEach((button, index) => {
  button.onclick = () => selectStage(index)
  button.onkeydown = event => {
    const step = {ArrowLeft:-1, ArrowRight:1}[event.key]
    if (!step) return
    event.preventDefault()
    const next = (index + step + stages.length) % stages.length
    stages[next].focus()
    selectStage(next)
  }
  button.disabled = false
  button.nextElementSibling.hidden = true
})
selectStage(2)
readout.hidden = false
