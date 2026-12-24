import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { CalendarDays } from 'lucide-react'
import { UI, useLang } from '../i18n.jsx'
import { WhatsAppIcon } from './Icons.jsx'
import { waLink } from '../data.js'

const DURATION = 6500

const SLIDES = [
  {
    bg: '/images/people-lawyers.png',
    main: '/images/lawyer-help.png',
    mainPos: 'center 34%',
    fit: 'cover',
    wa: 'Habari, nahitaji msaada wa kisheria',
  },
  {
    bg: '/images/people-lawyers.png',
    main: '/images/man-people.mp4',
    mainPos: 'center top',
    fit: 'cover',
    reverse: true,
    wa: 'Nataka kujua zaidi kuhusu huduma zenu',
  },
]

const HOME_COPY = {
  eyebrow: { sw: 'Msaada wa kisheria · Tanzania', en: 'Legal assistance · Tanzania', zh: '法律援助 · 坦桑尼亚' },
  title: { sw: 'Haki inaanza kwa kujua hatua', en: 'Justice starts with knowing', zh: '了解下一步，' },
  accent: { sw: 'inayofuata.', en: 'what comes next.', zh: '迈向公正。' },
  book: { sw: 'Panga appointment', en: 'Book an appointment', zh: '预约咨询' },
  intro: {
    sw: 'Una swali la kisheria? Anza kwa WhatsApp au panga muda wa kuzungumza na wakili.',
    en: 'Have a legal question? Start on WhatsApp or book a time to speak with an advocate.',
    zh: '有法律问题？通过 WhatsApp 联系我们，或预约与律师交谈。',
  },
}

const SLIDE2_COPY = {
  title: { sw: 'Ongea na wakili', en: 'Talk to a lawyer', zh: '与律师沟通' },
  title2: { sw: 'popote ulipo.', en: 'wherever you are.', zh: '无论身在何处。' },
  intro: {
    sw: 'Anza WhatsApp, weka miadi kwa simu au video, au kutana na wakili ana kwa ana.',
    en: 'Start on WhatsApp, book a phone or video appointment, or meet a lawyer in person.',
    zh: '通过 WhatsApp 开始咨询，预约电话或视频会谈，或与律师面对面交流。',
  },
  wa: { sw: 'Ongea nasi WhatsApp', en: 'Chat with us on WhatsApp', zh: '通过 WhatsApp 联系我们' },
  book: { sw: 'Weka Miadi', en: 'Book an Appointment', zh: '预约咨询' },
}

const textVariants = {
  hidden: { opacity: 0, y: 28 },
  show: (i) => ({ opacity: 1, y: 0, transition: { delay: 0.15 + i * 0.1, duration: 0.7, ease: [0.22, 1, 0.36, 1] } }),
  exit: { opacity: 0, y: -16, transition: { duration: 0.3 } },
}

export default function HeroSlider() {
  const { t } = useLang()
  const [index, setIndex] = useState(0)
  const [mobile, setMobile] = useState(() => typeof window !== 'undefined' && window.matchMedia('(max-width: 720px)').matches)

  useEffect(() => {
    const m = window.matchMedia('(max-width: 720px)')
    const onChange = () => setMobile(m.matches)
    m.addEventListener?.('change', onChange)
    return () => m.removeEventListener?.('change', onChange)
  }, [])

  useEffect(() => {
    if (mobile) { setIndex(0); return }
    const id = setTimeout(() => setIndex((i) => (i + 1) % SLIDES.length), DURATION)
    return () => clearTimeout(id)
  }, [index, mobile])

  const slide = SLIDES[index]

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

      <div className={`container hero-grid${slide.reverse ? ' hero-grid--rev' : ''}`}>
        <div className="hero-copy">
          <motion.div key={index} className="hero-copy-in" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.35 }}>
            <span className="home-eyebrow">{t(HOME_COPY.eyebrow)}</span>
            <motion.h1
              custom={1}
              variants={textVariants}
              initial="hidden"
              animate="show"
            >
              {index === 0 ? (
                <>{t(HOME_COPY.title)} <em>{t(HOME_COPY.accent)}</em></>
              ) : (
                <>{t(SLIDE2_COPY.title)}<br /><em>{t(SLIDE2_COPY.title2)}</em></>
              )}
            </motion.h1>
            <p className="home-hero-intro">{t(index === 0 ? HOME_COPY.intro : SLIDE2_COPY.intro)}</p>
            <motion.div className="hero-ctas" custom={3} variants={textVariants} initial="hidden" animate="show">
              <a href={waLink(slide.wa)} target="_blank" rel="noreferrer" className="btn btn-wa btn-lg">
                <WhatsAppIcon /> {t(index === 0 ? UI.cta.whatsapp : SLIDE2_COPY.wa)}
              </a>
              <a href="#book" className="btn btn-outline-gold btn-lg"><CalendarDays size={18} /> {t(index === 0 ? HOME_COPY.book : SLIDE2_COPY.book)}</a>
            </motion.div>
          </motion.div>
        </div>

        <div className="hero-visual">
          <motion.div key={index} className="arch" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.4 }}>
            {/\.(mp4|webm|ogg)(\?|$)/i.test(slide.main) ? (
              <video src={slide.main} autoPlay muted loop playsInline preload="metadata" style={{ objectPosition: slide.mainPos, objectFit: slide.fit }} />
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
