"use strict";
const local = location.origin === "http://127.0.0.1:5180";
const $ = id => document.getElementById(id);
const esc = s => String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
let he = localStorage.getItem("ll2-lang") === "he";
const t = (fr,iw) => he ? iw : fr;
const drawings = {
  plus:"M12 5v14M5 12h14", down:"m6 9 6 6 6-6", arrow:"M4 12h16m-6-6 6 6-6 6",
  bag:"M6 8a6 6 0 0 1 12 0l2 10a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3ZM9 8h6M8 20v-6h8v6",
  box:"m3 7 9-5 9 5v10l-9 5-9-5V7Zm0 0 9 5 9-5m-9 5v10M8 4.5l9 5",
  keys:"M13 12a5 5 0 1 0-1-4L3 17v4h4v-3h3v-3Zm4-5h.1",
  headphones:"M3 16v-4a9 9 0 0 1 18 0v4M3 13h5v8H5a2 2 0 0 1-2-2ZM21 13h-5v8h3a2 2 0 0 0 2-2Z",
  lock:"M6 10h12a2 2 0 0 1 2 2v8H4v-8a2 2 0 0 1 2-2Zm1 0V7a5 5 0 0 1 10 0v3m-5 4v2",
  close:"m6 6 12 12M18 6 6 18", check:"m4 12 5 5L20 6",
  refresh:"M4 4v6h6M4 10a8 8 0 1 1 1 7",
  list:"M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2",
  flow:"M3 12h4l3-8 4 16 3-8h4",
};
const ico=(key,size=18)=>`<svg class="${key}" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${drawings[key]}"/></svg>`;
const btn=(a,text,cls="ghost",attrs="")=>`<button type="button" data-action="${a}" class="${cls}" ${attrs}>${text}</button>`;
const on=b=>b?"on":"";
const label=k=>({
  lost:t("Objet perdu","אבדה"),found:t("Objet trouvé","מציאה"),bags:t("Sac à dos","תיק גב"),
  keys:t("Clés","מפתחות"),electronics:t("Casque audio","אוזניות"),
  pending_match:t("En attente de comparaison","ממתין להשוואה"),searching:t("Recherche ouverte","בחיפוש"),
  awaiting_return:t("Retour à confirmer","ממתין לאישור החזרה"),cancelled:t("Annulée","בוטל"),returned:t("Rendu","הוחזר"),
  pending:t("En attente","בהמתנה"),processing:t("En cours","בעיבוד"),completed:t("Terminée","הושלם"),failed:t("Échec définitif","נכשל"),
  login_required:t("401 · Connecte-toi pour lire tes annonces.","401 · יש להתחבר כדי לצפות בדיווחים."),
  not_found:t("404 · Cette fiche est introuvable ou appartient à un autre compte.","404 · הדיווח לא נמצא או שייך לחשבון אחר."),
  error:t("Lecture impossible. Réessaie depuis le laboratoire local.","הקריאה נכשלה. נסו שוב במעבדה המקומית."),
  saved:t("Annonce enregistrée. La recherche peut commencer.","הדיווח נשמר. אפשר להתחיל בחיפוש."),
  done:t("Recherche terminée. Aucune information privée n’est partagée.","החיפוש הסתיים. מידע פרטי לא שותף."),
  retry:t("Panne temporaire. La même demande reprend automatiquement dans 5 secondes.","תקלה זמנית. אותה בקשה תחודש אוטומטית בעוד 5 שניות."),
  grant:t("Résumé de test autorisé pour la perte du compte A.","התקציר אושר לצורך הדגמה עבור האבדה של חשבון A."),
  revoke:t("Autorisation retirée. Le résumé a disparu.","ההרשאה בוטלה. התקציר הוסר."),
  clue:t("Indice enregistré. Il reste privé.","הסימן נשמר באופן פרטי."),
  save_unconfirmed:t("Enregistrement non confirmé. Vérifie la liste avant de recommencer.","השמירה לא אושרה. יש לבדוק את הרשימה לפני ניסיון נוסף."),
  invalid_fields:t("Vérifie les champs du formulaire.","יש לבדוק את השדות בטופס."),
  reset:t("La démonstration a été réinitialisée.","ההדגמה אופסה."),
}[k]||k);
const account=x=>x?t("Compte ","חשבון ")+x:t("Connexion","כניסה");
const kinds=["bags","keys","electronics"];
const fields=()=>[t("Type d’annonce","סוג דיווח"),t("Objet","חפץ"),t("Date","תאריך"),t("Description","תיאור"),t("Lieu","מקום")];
const artwork=c=>ico(({bags:"bag",keys:"keys",electronics:"headphones"})[c]||"box",30);
const date=s=>new Date(s).toLocaleDateString(he?"he-IL":"fr-FR",{day:"numeric",month:"short",year:"numeric"});
const now=()=>new Date().toISOString();
const blank=()=>({owner:"A",cards:[],step:0,events:[],due:0,permission:false});
const storageKey="lostlink:sprint2:examples:1";
let model=blank();
if(!local) {
  try { const state=JSON.parse(localStorage.getItem(storageKey)); if(state?.cards&&Array.isArray(state.events))model=state; } catch {}
}
const save=()=>{if(!local)localStorage.setItem(storageKey,JSON.stringify(model));};
let api, selected=null, summaries=[], reasons=[], filter="all", page="mine", msg="", task=null, locked=false;
const own=()=>local?model.cards:model.cards.filter(r=>r.owner===model.owner);
function track(key){model.events.unshift({key,at:now()});save();}
// The server's J03 filter understands Hebrew. Both UI languages use
// the same fictional Hebrew inputs in the lab. Nothing is posted on load.
const localExamples={
 bags:{lost:"איבדתי תיק גב שחור עם רוכסן צהוב וכיס רשת בצד שמאל.",found:"נמצא תרמיל כהה. הריצ׳רץ׳ בצבע לימון ומשמאל יש תא מבד רשת."},
 keys:{lost:"שכחתי שלט לרכב עם מפתח קפיצי, שלושה כפתורים והסמל על הכפתור האמצעי מחוק.",found:"שלט של אוטו עם להב מתקפל שנפתח בלחיצה. מתוך 3 לחצנים רק האמצעי בלי ציור."},
 electronics:{lost:"איבדתי אוזניות שחורות עם מדבקה של חללית.",found:"מצאתי אוזניות שחורות עם מדבקה של חללית."}
};
const guided=(kind,code="bags")=>({
  report_type:kind,category_code:code,event_start:now(),location_kind:"known",
  location_label:t("Bibliothèque","ספרייה"),
  description:local?localExamples[code][kind]:code==="bags"?(kind==="lost"?t("Sac à dos orange, poche devant","תיק גב כתום עם כיס קדמי"):
    t("Sac orange trouvé près des livres","נמצא תיק כתום ליד הספרים")):label(code)
});
function simulate(data,example=false){
  const row={...data,report_id:crypto.randomUUID(),owner:model.owner,status:"pending_match",
    match_status:"pending",needs_more_clues:data.report_type==="found",example};
  model.cards.unshift(row);
  track("saved");
  return row;
}
const pill=s=>`<span class="pill ${esc(s)}">${ico(s==="completed"?"check":"flow",15)}${esc(label(s))}</span>`;
const steps=()=>[
 [t("Signale la perte","דיווח על אבדה"),t("Le compte A a perdu un sac orange. Crée son annonce pour démarrer la recherche.","חשבון A איבד תיק כתום. צרו דיווח כדי להתחיל את החיפוש."),t("Déclarer le sac perdu","דיווח על התיק שאבד")],
 [t("Passe au compte B","מעבר לחשבון B"),t("Une autre personne a trouvé un sac. Sa liste est séparée de celle du compte A.","מישהו אחר מצא תיק. רשימת הדיווחים שלו נפרדת מזו של חשבון A."),t("Ouvrir le compte B","כניסה לחשבון B")],
 [t("Ajoute la trouvaille","דיווח על מציאה"),t("Le compte B décrit le même sac avec d’autres mots. Sa fiche reste privée.","חשבון B מתאר את אותו התיק במילים אחרות. הדיווח נשאר פרטי."),t("Déclarer le sac trouvé","דיווח על התיק שנמצא")],
 [t("Vérifie la confidentialité","בדיקת פרטיות"),t("Depuis B, essaie d’ouvrir la perte de A. Le site doit refuser cet accès.","נסו לפתוח מחשבון B את דיווח האבדה של A. הגישה צריכה להיחסם."),t("Tester l’accès de B","בדיקת גישה של B")],
 [t("Provoque une panne","הדמיית תקלה"),t("Déconnecte les deux comptes. La demande reste en attente et reprend après cinq secondes.","מנתקים את שני החשבונות. הבקשה ממתינה וחוזרת לעיבוד כעבור חמש שניות."),t("Simuler la panne","הדמיית תקלה")],
 [t("Recherche en attente","החיפוש בהמתנה"),t("La reprise est programmée. Inutile de déclarer à nouveau le sac.","המשך הטיפול מתוזמן. אין צורך לדווח שוב."),t("Voir le suivi","מעקב")],
 [t("Reviens au compte A","חזרה לחשבון A"),t("La recherche a abouti. Vérifie qu’aucun détail de B n’est visible sans autorisation.","החיפוש הושלם. ודאו שאין פרטים של B ללא הרשאה."),t("Consulter ma perte","צפייה באבדה שלי")],
 [t("Autorise le résumé","אישור תקציר"),t("Pour ce test, joue le rôle de l’opérateur. Seules la catégorie et la mention « trouvé » seront visibles.","לצורך ההדגמה בלבד, אשרו כמפעיל להציג את הקטגוריה ואת סוג הדיווח בלבד."),t("Autoriser le résumé","אישור התקציר")],
 [t("Retire l’autorisation","ביטול ההרשאה"),t("Le résumé doit disparaître. Les deux annonces restent enregistrées.","התקציר ייעלם. שני הדיווחים יישארו שמורים."),t("Retirer le résumé","הסרת התקציר")],
 [t("Parcours terminé","ההדגמה הסתיימה"),t("Une seule proposition, même après la reprise. Retrouve chaque étape dans le suivi.","הצעה אחת גם אחרי חידוש הטיפול. אפשר לעיין בכל השלבים במעקב."),t("Voir le suivi","צפייה במעקב")],
];
function guide(){
 if(local)return `<aside class="panel guide"><div class="kicker">${ico("flow")} FastAPI · PostgreSQL</div><h3>${t("Laboratoire local","מעבדה מקומית")}</h3><p>${t("Déclare une perte avec A et une trouvaille avec B. Garde les exemples en hébreu pour le moteur. Une fois le traitement lancé sur le serveur, reviens avec A et actualise la liste.","דווחו על אבדה בחשבון A ועל מציאה בחשבון B. השתמשו בדוגמאות בעברית. אחרי הפעלת העיבוד בשרת, חזרו לחשבון A ורעננו את הרשימה.")}</p>${btn("reload",ico("refresh")+t("Actualiser","רענון"),"primary")}</aside>`;
 const s=model.step,[h,p,a]=steps()[s];
 return `<aside class="panel guide">
 <div class="between"><span class="kicker">${t("Démo guidée","הדגמה מודרכת")}</span><span class="helper" dir="ltr">${Math.min(s+1,9)} / 9</span></div>
 <div class="progress">${Array.from({length:9},(_,i)=>`<i class="${on(i<=s)}"></i>`).join("")}</div>
 <h3>${h}</h3><p>${p}</p>${btn("advance",a+ico("arrow"),"primary")}</aside>`;
}
function detail(){
 const r=selected;
 const can=local?r.allowed_actions:r.needs_more_clues?["complete_clues"]:r.report_type==="lost"?["read_summaries"]:[];
 const pairs=[...fields(),t("État de l’annonce","מצב הדיווח"),t("Dernière comparaison","השוואה אחרונה")];
 const shown=r.example?guided(r.report_type):r;
 const vals=[label(r.report_type),label(r.category_code),date(r.event_start),shown.description||"—",(r.customPlace?r:shown).location_label||"—",label(r.status),label(r.match_status)];
 const summary=can.includes("read_summaries")?`<div class="info"><strong>${t("Résumés autorisés","תקצירים מאושרים")}</strong><p>${summaries.length?summaries.map(x=>esc(t("Objet trouvé · ","מציאה · ")+label(x.category_code))).join("<br>"):t("Aucun résumé visible.","אין תקציר זמין.")}</p></div>`:"";
 const hints=local&&can.includes("read_summaries")&&reasons.length?`<div class="info"><strong>${t("Piste à vérifier","הצעה לבדיקה בלבד")}</strong>${reasons.map(x=>`<p dir="auto">${esc(t("Les deux annonces indiquent la même catégorie d’objet.",x.reason_he))}</p>`).join("")}</div>`:"";
 return `<article class="panel details"><div class="between"><h3>${t("Ma fiche","הדיווח שלי")}</h3>${btn("back",ico("close"),"ghost",`aria-label="${t("Fermer","סגירה")}"`)}</div><dl>${pairs.map((x,i)=>`<dt>${x}</dt><dd dir="auto">${esc(vals[i])}</dd>`).join("")}</dl>${summary}${hints}<div class="actions">${can.includes("complete_clues")?btn("clues",t("Ajouter un indice privé","הוספת סימן מזהה פרטי"),"outline"):""}${btn("back",t("Retour à la liste","חזרה לרשימה"))}</div></article>`;
}
function myList(){
 const rows=own().filter(r=>filter==="all"||r.report_type===filter);
 if(!model.owner)return `<div class="panel empty"><div class="stamp">${ico("lock",28)}</div><h3>${t("Session fermée","החשבון מנותק")}</h3><p class="helper">${t("Reconnecte-toi pour consulter tes annonces.","יש להתחבר מחדש לצפייה בדיווחים.")}</p>${btn("account",t("Se connecter","כניסה לחשבון"))}</div>`;
 if(selected)return detail();
 if(local&&msg==="error")return `<div class="panel empty"><h3>${label("error")}</h3>${btn("reload",t("Réessayer","לנסות שוב"))}</div>`;
 if(!rows.length)return `<div class="panel empty"><div class="stamp">${ico("box",32)}</div><h3>${filter==="all"?t("Aucune annonce pour le moment","עדיין אין דיווחים"):t("Aucune annonce de ce type","אין דיווח מהסוג הזה")}</h3><p class="helper">${t("Les objets que tu déclares apparaissent ici, dans ton espace privé.","כאן יופיעו הפריטים שעליהם דיווחת, באזור האישי שלך.")}</p>${btn(filter==="all"?"new":"all",filter==="all"?ico("plus")+t("Créer une annonce","יצירת דיווח"):t("Tout afficher","הצגת הכול"))}</div>`;
 return rows.map(r=>`<article class="panel row"><div class="stamp ${r.report_type==="lost"?"orange":""}">${artwork(r.category_code)}</div><div class="middle"><h3>${esc(label(r.category_code))}</h3><p class="helper">${label(r.report_type)} · ${date(r.event_start)}</p><p>${esc(label(r.status))}</p></div>${pill(r.match_status)}${btn("read:"+r.report_id,t("Ouvrir","לצפייה")+ico("arrow"))}</article>`).join("");
}
function journal(){
 const entries=local?own().map(r=>({key:r.match_status,at:r.event_start})):model.events;
 return `<section class="journal"><div class="heading between"><h2>${t("Suivi des recherches","מעקב אחר חיפושים")}</h2>${btn("mine",t("Mes annonces","הדיווחים שלי"),"outline")}</div><div class="workspace"><div class="panel"><h3>${local?t("État actuel","מצב נוכחי"):t("Historique de la démo","היסטוריית ההדגמה")}</h3>
 ${entries.length?entries.map(e=>`<div class="line"><code dir="ltr">${new Date(e.at).toLocaleTimeString("fr-FR")}</code><span>${esc(label(e.key))}</span></div>`).join(""):`<p class="info">${t("Crée une annonce pour démarrer.","צרו דיווח כדי להתחיל.")}</p>`}
 ${!local&&model.step===9?btn("reset",ico("refresh")+t("Rejouer la démo","הדגמה חוזרת"),"outline"):""}</div>
 <aside class="panel"><h3>${t("États du traitement","מצבי העיבוד")}</h3>${["pending","processing","completed","failed"].map(k=>`<div class="line"><code dir="ltr">${k}</code>${pill(k)}</div>`).join("")}
 <p class="helper">${t("Une recherche terminée peut aussi n’avoir donné aucun résultat.","חיפוש שהסתיים יכול להסתיים גם ללא תוצאה.")}</p></aside></div></section>`;
}
function render(){
 document.documentElement.lang=he?"he":"fr";document.documentElement.dir=he?"rtl":"ltr";
 const mine=t("Mes annonces","הדיווחים שלי");
 document.title="LostLink · "+mine;
 $("languages").innerHTML=btn("fr","FR",on(!he),'lang="fr"')+btn("he","עברית",on(he),'lang="he"');
 $("profile").innerHTML=btn("account",`<span class="avatar">${esc(model.owner||"–")}</span><b>${account(model.owner)}</b>${ico("down",15)}`,"name",`aria-label="${account(model.owner)}"`);
 $("nav").innerHTML=btn("mine",ico("list")+mine,on(page==="mine"))+btn("log",ico("flow")+t("Suivi","מעקב"),on(page==="log"));
 $("notice").innerHTML=msg?`<div class="notice ${["not_found","login_required","retry","error","invalid_fields","save_unconfirmed"].includes(msg)?"err":""}"><span>${esc(label(msg))}</span>${btn("dismiss",ico("close"),"",`aria-label="${t("Fermer","סגירה")}"`)}</div>`:"";
 $("content").innerHTML=page==="log"?journal():`<section class="hero"><img src="journey.svg" class="art" alt=""><div class="copy">
 <div class="kicker"><span class="dot"></span>${local?t("Laboratoire local","מעבדה מקומית"):t("Démo interactive","הדגמה אינטראקטיבית")}</div>
 <h1>${t("Perdu ou trouvé ?","איבדתם או מצאתם?")}</h1><p>${t("Déclare un objet et retrouve le suivi de ta recherche à chaque connexion.","דווחו על חפץ ועקבו אחר מצב החיפוש בכל כניסה לחשבון.")}</p>
 ${btn(model.owner?"new":"account",ico("plus",20)+(model.owner?t("Nouvelle annonce","דיווח חדש"):t("Se connecter","כניסה לחשבון")),"primary")}</div></section>
 <section><div class="heading between"><h2>${mine}<span class="count">${own().length}</span></h2>
 <div class="tabs">${["all","lost","found"].map((k,i)=>btn(k,[t("Toutes","הכול"),t("Perdues","אבדות"),t("Trouvées","מציאות")][i],on(filter===k))).join("")}</div></div>
 <div class="workspace"><div>${myList()}</div>${guide()}</div></section>`;
 $("footer").innerHTML=`<span class="alone">${ico("lock",16)}${local?t("Comptes fictifs · Mode de comparaison choisi sur le serveur","חשבונות לדוגמה · מצב ההשוואה נבחר בשרת"):t("Simulation dans ce navigateur · Données fictives uniquement","הדמיה בדפדפן · נתונים לדוגמה בלבד")}</span>`+(local?btn("reload",ico("refresh")+t("Actualiser","רענון")):btn("reset",ico("refresh")+t("Réinitialiser","איפוס ההדגמה")));
}
function modal(title,body){
 const d=$("dialog");
 d.innerHTML=`<div class="between"><h2 id="title">${title}</h2>${btn("close",ico("close"),"ghost",`aria-label="${t("Fermer","סגירה")}"`)}</div>${body}`;
 if(!d.open)d.showModal();
}
function form(clue){
 const f=fields(), k=filter==="found"?"found":"lost", d=guided(k);
 const dropdown=(name,choices)=>`<select name="${name}">${choices.map(c=>`<option value="${c}" ${k===c?"selected":""}>${label(c)}</option>`).join("")}</select>`;
 const contents=clue?`<label>${t("Signe distinctif fictif","סימן מזהה לדוגמה")}<textarea name="clue" maxlength="1000" required></textarea></label>`:
 `<div class="group"><label>${f[0]}${dropdown("type",["lost","found"])}</label><label>${f[1]}${dropdown("category",kinds)}</label></div><label>${f[3]}<textarea name="text" maxlength="500" rows="3" required dir="auto">${esc(d.description)}</textarea></label><label>${f[4]}<input name="place" maxlength="100" required dir="auto" value="${esc(d.location_label)}"></label>`;
 modal(clue?t("Indice privé","סימן מזהה פרטי"):t("Nouvelle annonce","דיווח חדש"),`<form id="edit">${contents}<p class="helper">${t("Utilise uniquement des exemples fictifs.","יש להשתמש בנתונים דמיוניים בלבד.")}</p><button type="submit" class="primary">${t("Enregistrer","שמירה")}</button></form>`);
 const el=$("edit");
 if(!clue)el.onchange=e=>{
   if(!["type","category"].includes(e.target.name))return;
   const data=new FormData(el),desc=el.elements.text;
   if(desc.value===desc.defaultValue)desc.value=desc.defaultValue=guided(data.get("type"),data.get("category")).description;
 };
 el.onsubmit=async e=>{
   e.preventDefault();if(locked)return;
   const data=new FormData(el);
   if((clue?!data.get("clue").trim():!data.get("place").trim()||!data.get("text").trim())){
     const field=el.elements[clue?"clue":!data.get("place").trim()?"place":"text"];
     field.setCustomValidity(label("invalid_fields"));field.reportValidity();field.oninput=()=>field.setCustomValidity("");return;
   }
   await execute(async()=>{
     $("dialog").close();
     if(clue){
       if(local)unwrap(await api.completeClues(selected.report_id,data.get("clue").trim()));
       else selected.needs_more_clues=false;
       selected=null;msg="clue";await refresh();return;
     }
     const row={...guided(data.get("type"),data.get("category")),description:data.get("text").trim(),location_label:data.get("place").trim()};
     if(local)unwrap(await api.saveReport(row));
     else {
       const guideLoss=model.step===0&&model.owner==="A"&&row.report_type==="lost"&&row.category_code==="bags"&&row.description===guided("lost").description;
       const guideFind=model.step===2&&model.owner==="B"&&row.report_type==="found"&&row.category_code==="bags"&&row.description===guided("found").description;
       const item=simulate(row,guideLoss||guideFind);
       if(row.location_label!==guided(row.report_type).location_label)item.customPlace=true;
       if(item.example)model.step++;else item.due=Date.now()+2500;
     }
     selected=null;filter="all";msg="saved";await refresh();
   });
 };
}
function unwrap(result){
 if(!result.ok)throw new Error(result.code);
 return result.data;
}
async function refresh(){
 if(!local||!model.owner)return;
 model.cards=unwrap(await api.loadMyReports()).reports;
}
async function switchTo(who){
 selected=null;summaries=[];reasons=[];filter="all";page="mine";
 if(local){
   model.cards=[];model.owner="";
   const out=await fetch("/api/auth/logout",{method:"POST"});
   if(out.status!==204)throw new Error("error");
   if(who){
     const r=await fetch("/api/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({email:who.toLowerCase()+"@example.org",password:"lab-only"})});
     if(!r.ok)throw new Error("login_required");
   }
 }
 model.owner=who;
 if(!local&&model.step===1&&who==="B")model.step=2;
 await refresh();
}
async function read(id){
 selected=null;summaries=[];reasons=[];
 if(!model.owner)throw new Error("login_required");
 if(local){
   const row=unwrap(await api.loadReport(id));
   if(row.allowed_actions.includes("read_summaries")){
     summaries=unwrap(await api.loadFoundSummaries(id)).summaries;
     reasons=unwrap(await api.loadMatchReasons(id)).suggestions;
   }
   selected=row;
 }else{
   selected=own().find(r=>r.report_id===id);
   if(!selected)throw new Error("not_found");
   if(model.permission&&selected.example&&selected.report_type==="lost")summaries=[{category_code:"bags"}];
 }
}
const loss=()=>model.cards.find(r=>r.example&&r.report_type==="lost");
async function advance(){
 selected=null;filter="all";
 switch(model.step){
 case 0: await switchTo("A");simulate(guided("lost"),true);msg="saved";break;
 case 1: await switchTo("B");return;
 case 2: await switchTo("B");simulate(guided("found"),true);msg="saved";break;
 case 3: await switchTo("B");model.step=4;track("not_found");await read(loss().report_id);return;
 case 4: await switchTo("");model.due=Date.now()+5000;msg="retry";track("retry");break;
 case 5: case 9:page="log";return;
 case 6: await switchTo("A");await read(loss().report_id);break;
 case 7:case 8:
   await switchTo("A");model.permission=model.step===7;
   msg=model.permission?"grant":"revoke";track(msg);await read(loss().report_id);break;
 }
 model.step++;
}
function tick(){
 if(locked||local)return;
 let changed=false;
 for(const r of model.cards){
   const due=r.example?model.due:r.due;
   if(!due||r.match_status==="completed")continue;
   const status=Date.now()>=due?"completed":Date.now()>=due-1200?"processing":"pending";
   if(status!==r.match_status){r.match_status=status;if(status==="completed")r.status="searching";changed=true;}
 }
 if(changed){
   if(model.step===5&&Date.now()>=model.due){model.step=6;msg="done";track("done");}
   else track(model.cards.some(r=>r.match_status==="processing")?"processing":"completed");
   save();render();
 }
}
async function execute(fn){
 if(locked)return;
 locked=true;
 try{await fn();}catch(e){
   msg=["not_found","login_required","save_unconfirmed","invalid_fields"].includes(e.message)?e.message:"error";
   if(local){model.cards=[];if(msg==="login_required")model.owner="";}
   selected=null;summaries=[];reasons=[];
 }finally{locked=false;save();render();}
}
document.addEventListener("click",e=>{
 const key=e.target.closest("[data-action]")?.dataset.action;
 if(!key||locked)return;
 const [action,id]=key.split(":");
 if(action==="close")return $("dialog").close();
 if(action==="account")return modal(t("Changer de compte","החלפת חשבון"),`<div class="flow">${["A","B"].map(x=>btn("switch:"+x,`<span class="avatar">${x}</span>${account(x)} ${model.owner===x?ico("check"):""}`,"outline")).join("")}${model.owner?btn("switch:",t("Se déconnecter","יציאה")):""}</div>`);
 if(action==="new"||action==="clues")return form(action==="clues");
 if(action==="reset")return modal(t("Repartir de zéro ?","להתחיל מחדש?"),`<div class="flow"><p>${t("Seuls les exemples enregistrés dans cette démo seront effacés.","רק הדוגמאות שנשמרו בהדגמה זו יימחקו.")}</p>${btn("confirm",t("Réinitialiser","איפוס"),"primary")}${btn("close",t("Annuler","ביטול"))}</div>`);
 execute(async()=>{
   if(action==="he"||action==="fr"){he=action==="he";localStorage.setItem("ll2-lang",action);return;}
   msg="";$("dialog").close();
   if(action==="switch")await switchTo(id);
   if(action==="mine"||action==="log"){page=action;selected=null;await refresh();}
   if(action==="advance"){await advance();if(selected)requestAnimationFrame(()=>document.querySelector(".heading")?.scrollIntoView({block:"start"}));}
   if(action==="confirm"){model=blank();filter="all";page="mine";selected=null;summaries=[];reasons=[];msg="reset";}
   if(action==="read"){await read(id);requestAnimationFrame(()=>document.querySelector(".heading")?.scrollIntoView({block:"start"}));}
   if(action==="back"||action==="reload"){selected=null;await refresh();}
   if(["all","lost","found"].includes(action)){filter=action;selected=null;await refresh();}
 });
});
if(local){
 model.owner="";
 execute(async()=>{api=await import("/reportsApi.js");await switchTo("A");});
}else{
 render();tick();setInterval(tick,400);
}
