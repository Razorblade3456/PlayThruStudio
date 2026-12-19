'use strict';
(()=>{
 const key='playthru.appearance';
 const apply=value=>{
  const theme=['adventure','classic'].includes(value)?value:'arcade';
  document.documentElement.dataset.theme=theme;
  return theme;
 };
 let saved;
 try{saved=localStorage.getItem(key);}catch{}
 apply(saved);
 window.setStudioTheme=value=>{
  const theme=apply(value);
  try{localStorage.setItem(key,theme);}catch{}
 };
})();
