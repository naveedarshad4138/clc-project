import { useEffect, useRef } from 'react'
import { motion } from 'framer-motion'
import { CalendarDays } from 'lucide-react'
import { UI, useLang } from '../i18n.jsx'
import { WhatsAppIcon } from './Icons.jsx'
import { waLink } from '../data.js'

const SLIDES = [
  {
    bg: '/images/people-lawyers.png',
    main: '/images/man-people.mp4',
    mainPos: 'center top',
    fit: 'cover',
    wa: 'Nataka kujua zaidi kuhusu huduma zenu',
  },
]

const HOME_COPY = {
  eyebrow: { sw: 'Msaada wa kisheria · Tanzania', en: 'Legal assistance · Tanzania', zh: '法律援助 · 坦桑尼亚' },
  title: { sw: 'Ongea na wakili', en: 'Talk to a lawyer', zh: '与律师沟通' },
  title2: { sw: 'popote ulipo.', en: 'wherever you are.', zh: '无论身在何处。' },
  intro: {
    sw: 'Anza WhatsApp, weka miadi kwa simu au video, au kutana na wakili ana kwa ana.',
    en: 'Start on WhatsApp, book a phone or video appointment, or meet a lawyer in person.',
    zh: '通过 WhatsApp 开始咨询，预约电话或视频会谈，或与律师面对面交流。',
  },
  wa: { sw: 'Ongea nasi WhatsApp', en: 'Chat with us on WhatsApp', zh: '通过 WhatsApp 联系我们' },
  book: { sw: 'Appointment', en: 'Appointment', zh: '预约咨询' },
}

const textVariants = {
  hidden: { opacity: 0, y: 28 },
  show: (i) => ({ opacity: 1, y: 0, transition: { delay: 0.15 + i * 0.1, duration: 0.7, ease: [0.22, 1, 0.36, 1] } }),
  exit: { opacity: 0, y: -16, transition: { duration: 0.3 } },
}

function HeroVideo({ src, style }) {
  const ref = useRef(null)
  useEffect(() => {
    const v = ref.current
    if (!v) return
    v.muted = true
    v.defaultMuted = true
    const play = () => { v.play().catch(() => {}) }
    play()
    v.addEventListener('loadeddata', play)
    return () => v.removeEventListener('loadeddata', play)
  }, [src])
  return (
    <video
      ref={ref}
      src={src}
      autoPlay
      muted
      loop
      playsInline
      preload="auto"
      controls={false}
      disablePictureInPicture
      style={{ ...style, pointerEvents: 'none' }}
    />
  )
}

export default function HeroSlider() {
  const { t } = useLang()
  const slide = SLIDES[0]

  return (
    <section id="home" className="hero">
      <motion.div
        className="hero-bg"
        style={{ backgroundImage: `url(${slide.bg})` }}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 1.1 }}
      />
      <div className="hero-shade" />
      <div className="hero-sweep" />
      <div className="hero-dust" />
      <div className="hero-pattern" />
      <div className="orb orb-1" />
      <div className="orb orb-2" />

      <div className="container hero-grid">
        <div className="hero-copy">
          <motion.div className="hero-copy-in" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.35 }}>
            {/* <span className="home-eyebrow">{t(HOME_COPY.eyebrow)}</span> */}
            <motion.h1
              custom={1}
              variants={textVariants}
              initial="hidden"
              animate="show"
            >
              {t(HOME_COPY.title)}<br /><em>{t(HOME_COPY.title2)}</em>
            </motion.h1>
            <p className="home-hero-intro">{t(HOME_COPY.intro)}</p>
            <motion.div className="hero-ctas" custom={3} variants={textVariants} initial="hidden" animate="show">
              <a href={waLink(slide.wa)} target="_blank" rel="noreferrer" className="btn btn-wa btn-lg">
                <WhatsAppIcon /> {t(HOME_COPY.wa)}
              </a>
              <a href="#book" className="btn btn-outline-gold btn-lg"><CalendarDays size={18} /> {t(HOME_COPY.book)}</a>
            </motion.div>
          </motion.div>
        </div>

        <div className="hero-visual">
          <motion.div className="arch" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.4 }}>
            {/\.(mp4|webm|ogg)(\?|$)/i.test(slide.main) ? (
              <HeroVideo src={slide.main} style={{ objectPosition: slide.mainPos, objectFit: slide.fit }} />
            ) : (
              <img src={slide.main} alt="" style={{ objectPosition: slide.mainPos, objectFit: slide.fit }} />
            )}
            <span className="home-photo-label" aria-hidden="true">Community Legal Clinic</span>
          </motion.div>
        </div>
      </div>
    </section>
  )
}
