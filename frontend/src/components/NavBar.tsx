"use client"

import { Home, User, Briefcase, Utensils } from 'lucide-react'
import { NavBar } from "../components/ui/tubelight-navbar"
import { useEffect } from 'react'

export function NavBarDemo() {
  const navItems = [
    { name: 'Home', url: '#', icon: Home },
    { name: 'Order Now', url: '/order', icon: Utensils },
    { name: 'Why Us?', url: '#features', icon: User },
    { name: 'About Us', url: '#about', icon: Briefcase },
  ]

  useEffect(() => {
    document.documentElement.style.scrollBehavior = 'smooth'
    
    return () => {
      document.documentElement.style.scrollBehavior = 'auto'
    }
  }, [])

  return (
    <div
      style={{
        position: "sticky",
        top: 0,
        zIndex: 100,
        width: "100%",
        background: "#000",
        padding: "0.5rem 0",
        boxShadow: "0 2px 8px rgba(0,0,0,0.15)",
      }}
    >
      <NavBar
        items={navItems}
        className="text-white"
      />
    </div>
  )
}