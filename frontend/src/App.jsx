import { useEffect, useState } from 'react'

const API_BASE_URL = 'http://localhost:8000'

function App() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(`${API_BASE_URL}/health`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json()
      })
      .then((data) => setHealth(data))
      .catch((err) => setError(err.message))
  }, [])

  return (
    <main className="min-h-screen bg-green-50 flex items-center justify-center p-6">
      <div className="bg-white rounded-xl shadow-md p-8 max-w-md w-full text-center space-y-4">
        <h1 className="text-3xl font-bold text-green-800">
          Hello KrishakBandhu
        </h1>
        <p className="text-gray-600 text-sm">
          Odia-first voice assistant for Odisha government agricultural schemes
        </p>

        <div className="pt-2 border-t border-gray-100 text-sm">
          <span className="font-medium text-gray-700">Backend status: </span>
          {health && (
            <span className="inline-block px-2 py-0.5 rounded bg-green-100 text-green-800 font-mono">
              {JSON.stringify(health)}
            </span>
          )}
          {error && (
            <span className="inline-block px-2 py-0.5 rounded bg-red-100 text-red-700 font-mono">
              Error: {error}
            </span>
          )}
          {!health && !error && (
            <span className="text-gray-400">Checking...</span>
          )}
        </div>
      </div>
    </main>
  )
}

export default App
