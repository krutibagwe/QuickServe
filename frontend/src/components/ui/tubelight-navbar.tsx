// "use client"

// import React, { useState } from "react"
// import { motion } from "framer-motion"
// import Link from "next/link"
// import { LucideIcon } from "lucide-react"
// import { cn } from "../../lib/utils"

// interface NavItem {
//   name: string
//   url: string
//   icon: LucideIcon
// }

// interface NavBarProps {
//   items: NavItem[]
//   className?: string
// }

// export function NavBar({ items, className }: NavBarProps) {
//   const [activeTab, setActiveTab] = useState(items[0].name)

//   const handleClick = (e: React.MouseEvent<HTMLAnchorElement>, item: NavItem) => {
//     if (item.url.startsWith("#")) {
//       e.preventDefault()
//       setActiveTab(item.name)
//       const element = document.querySelector(item.url)
//       if (element) {
//         element.scrollIntoView({ behavior: "smooth" })
//       }
//     } else if (item.url === "#") {
//       e.preventDefault()
//       setActiveTab(item.name)
//       window.scrollTo({ top: 0, behavior: "smooth" })
//     } else {
//       setActiveTab(item.name)
//     }
//   }

//   return (
//     <div
//       className={cn(
//         "fixed top-0 left-0 right-0 z-50 bg-black/90 backdrop-blur-md border-b border-white/10 shadow-lg", // solid black bar with subtle transparency
//         className,
//       )}
//     >
//       <div className="flex justify-center items-center gap-6 py-4 px-6 max-w-5xl mx-auto">
//         {items.map((item) => {
//           const Icon = item.icon
//           const isActive = activeTab === item.name

//           return (
//             <div key={item.name} className="relative">
//               {/* Glow effect for active item */}
//               {isActive && (
//                 <motion.div
//                   layoutId="lamp"
//                   className="absolute -top-2 left-1/2 -translate-x-1/2 w-14 h-1 bg-yellow-300 rounded-t-full z-20"
//                   initial={false}
//                   transition={{
//                     type: "spring",
//                     stiffness: 300,
//                     damping: 30,
//                   }}
//                 >
//                   <div className="absolute w-16 h-8 bg-yellow-400/30 rounded-full blur-lg -top-4 -left-2 z-10" />
//                   <div className="absolute w-12 h-6 bg-yellow-400/40 rounded-full blur-md -top-2 -left-0 z-20" />
//                   <div className="absolute w-8 h-4 bg-yellow-400/60 rounded-full blur-sm -top-1 left-2 z-30" />
//                 </motion.div>
//               )}

//               <Link
//                 href={item.url}
//                 onClick={(e) => handleClick(e, item)}
//                 className={cn(
//                   "relative cursor-pointer text-sm font-semibold px-6 py-2 rounded-full transition-colors block",
//                   "text-white hover:text-yellow-300",
//                   isActive && "bg-yellow-300/20 text-yellow-300",
//                 )}
//               >
//                 <span className="hidden md:inline">{item.name}</span>
//                 <span className="md:hidden">
//                   <Icon size={20} strokeWidth={2.5} />
//                 </span>

//                 {/* Animated background glow for active tab */}
//                 {isActive && (
//                   <motion.div
//                     layoutId="lampBg"
//                     className="absolute inset-0 w-full bg-yellow-300/10 rounded-full -z-10"
//                     initial={false}
//                     transition={{
//                       type: "spring",
//                       stiffness: 300,
//                       damping: 30,
//                     }}
//                   />
//                 )}
//               </Link>
//             </div>
//           )
//         })}
//       </div>
//     </div>
//   )
// }

"use client"

import React, { useState } from "react"
import { motion } from "framer-motion"
import Link from "next/link"
import { LucideIcon } from "lucide-react"
import { cn } from "../../lib/utils"

interface NavItem {
  name: string
  url: string
  icon: LucideIcon
}

interface NavBarProps {
  items: NavItem[]
  className?: string
}

export function NavBar({ items, className }: NavBarProps) {
  const [activeTab, setActiveTab] = useState(items[0].name)

  const handleClick = (e: React.MouseEvent<HTMLAnchorElement>, item: NavItem) => {
    if (item.url === "#") {
      e.preventDefault()
      setActiveTab(item.name)
      window.scrollTo({ top: 0, behavior: "smooth" })
    } else if (item.url.startsWith("#")) {
      e.preventDefault()
      setActiveTab(item.name)
      // Only call querySelector if url is not just "#"
      if (item.url.length > 1) {
        const element = document.querySelector(item.url)
        if (element) {
          element.scrollIntoView({ behavior: "smooth" })
        }
      }
    } else {
      setActiveTab(item.name)
    }
  }

  return (
    <div
      className={cn(
        "fixed top-0 left-0 right-0 z-50 bg-black/90 backdrop-blur-md border-b border-white/10 shadow-lg",
        className,
      )}
    >
      <div className="flex justify-center items-center gap-6 py-4 px-6 max-w-5xl mx-auto">
        {items.map((item) => {
          const Icon = item.icon
          const isActive = activeTab === item.name

          return (
            <div key={item.name} className="relative">
              <Link
                href={item.url}
                onClick={(e) => handleClick(e, item)}
                className={cn(
                  "relative cursor-pointer text-sm font-semibold px-6 py-2 rounded-full transition-colors block",
                  "text-white hover:text-gray-300",
                  isActive && "bg-white/20 text-white",
                )}
              >
                <span className="hidden md:inline">{item.name}</span>
                <span className="md:hidden">
                  <Icon size={20} strokeWidth={2.5} />
                </span>

                {/* Animated glowing background for active tab */}
                {isActive && (
                  <motion.div
                    layoutId="lampBg"
                    className="absolute inset-0 w-full bg-white/10 rounded-full -z-10"
                    initial={false}
                    transition={{
                      type: "spring",
                      stiffness: 300,
                      damping: 30,
                    }}
                  />
                )}
              </Link>
            </div>
          )
        })}
      </div>
    </div>
  )
}
