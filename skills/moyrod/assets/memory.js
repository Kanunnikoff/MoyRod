for (const group of all(".memVoice")) {
  const player = group.querySelector("audio,video");
  const turns = [...group.querySelectorAll("button")];
  for (const turn of turns) turn.onclick = async () => {
    player.currentTime = Number(turn.dataset.start);
    update();
    try { await player.play(); } catch { player.focus(); }
  };
  const update = () => {
    for (const turn of turns) turn.classList.toggle("speaking",
      player.currentTime >= Number(turn.dataset.start) && player.currentTime < Number(turn.dataset.end));
  };
  for (const event of ["timeupdate","seeked","ended"]) player.addEventListener(event,update);
}
