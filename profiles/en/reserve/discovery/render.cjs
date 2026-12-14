// Render in a scratch directory with Node, sharp and ffmpeg on PATH.
const sharp = require("sharp");
const fs = require("node:fs");
const { execFileSync } = require("node:child_process");
const films = [
  ["two-takes", "#ffe4da","#993b24","TWO TAKES", [
    ["A rough day.","You walk in.","What helps?", "Pick before you ask your partner."],
    ["A little quiet","or a chance","to talk?", "Now ask them the same question."],
    ["Would you","have guessed","their answer?", "Try five cards together. One phone."],
    ["Play","Two Takes","for free.", "ikigaiguide.dk/en/conversation-cards"]
  ]],
  ["big-five","#e1edce","#2c6244","BIG FIVE", [
    ["First to speak","in a meeting.", "First to leave","the party.","Sound familiar?"],
    ["Think of a","room where","you go quiet.", "Who else is in it?"],
    ["One room","is a small","sample.", "Think about how you usually feel."],
    ["Try the free","Big Five","profile.", "ikigaiguide.dk/en/big-five"]
  ]]
];
const W=1080,H=1920;
const escapeText = s => s.replaceAll("&","&amp;").replaceAll("<","&lt;");
async function render([id,bg,ink,label,cards]) {
  const dir = id + "-frames";
  fs.mkdirSync(dir,{recursive:true});
  for (const [j,card] of cards.entries()) {
    const lines = card.slice(0,-1), caption=card.at(-1);
    const marks = Array.from({length:4},(_,k)=>'<rect x="'+(98+205*k)+'" y="286" width="184" height="9" rx="4" fill="'+ink+'" opacity="'+(j>=k?1:.17)+'"/>').join("");
    const rings = Array.from({length:7},(_,k)=>'<ellipse cx="'+(565+j*34)+'" cy="145" rx="'+(360+k*68)+'" ry="'+(261+k*45)+'" stroke="'+ink+'" fill="none" stroke-width="4" opacity=".22" transform="rotate('+(18*k+8*j)+' 540 190)"/>').join("");
    let art = '<svg width="1080" height="1920" xmlns="http://www.w3.org/2000/svg"><rect width="1080" height="1920" fill="'+bg+'"/>'+rings+marks+
    '<g font-family="Arial, sans-serif" fill="'+ink+'"><text x="100" y="424" font-weight="bold" letter-spacing="6" font-size="35">'+label+'</text>'+
    lines.map((s,i)=>'<text x="90" y="'+(710+i*136)+'" font-size="'+Math.min(126,Math.floor(1420/s.length))+'" font-weight="bold" letter-spacing="-5" fill="'+(i===lines.length-1?ink:"#202f29")+'">'+escapeText(s)+'</text>').join("")+
    '<rect x="100" y="1245" width="82" height="8" fill="'+ink+'"/><text x="97" y="1340" font-weight="bold" font-size="'+(j===3?40:43)+'">'+escapeText(caption)+'</text>'+
    '<text x="100" y="1530" font-size="34" letter-spacing="1">the ikigai guide</text></g></svg>';
    await sharp(Buffer.from(art)).resize(W,H).png().toFile(dir+"/"+j+".png");
  }
  execFileSync("ffmpeg",["-hide_banner","-loglevel","error","-y","-framerate","1/4","-i",dir+"/%d.png","-vf","fps=24,format=yuv420p","-c:v","libx264","-preset","fast","-crf","20","-movflags","+faststart",id+".mp4"]);
  const thumbs=await Promise.all(cards.map((_,j)=>sharp(dir+"/"+j+".png").resize(230).toBuffer()));
  await sharp({create:{width:920,height:409,channels:3,background:bg}}).composite(thumbs.map((input,i)=>({input,left:230*i,top:0}))).png().toFile(id+"-check.png");
}
(async()=>{for(const film of films)await render(film)})().catch(err=>{console.error(err);process.exit(1)});
