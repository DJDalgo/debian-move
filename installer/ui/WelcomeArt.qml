import QtQuick

// A pair of desktops joined by a moving folder. Draw at display resolution.
Canvas {
    id: art
    implicitWidth: 450
    implicitHeight: width * .46
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        const c = getContext("2d")
        c.reset()
        c.clearRect(0,0,width,height)
        const k = Math.min(width/480,height/224)
        c.translate((width-480*k)/2,(height-224*k)/2)
        c.scale(k,k)
        function r(x,y,w,h,corner,color) {
            c.beginPath(); c.roundedRect(x,y,w,h,corner,corner); c.fillStyle=color; c.fill()
        }
        function line(p,color,width) {
            c.beginPath(); c.moveTo(p[0],p[1])
            for(let i=2;i<p.length;i+=2)c.lineTo(p[i],p[i+1])
            c.lineCap="round";c.lineJoin="round";c.lineWidth=width;c.strokeStyle=color;c.stroke()
        }
        function screen(x,y,back,shade) {
            r(x+77,y+109,20,20,2,"#7f83aa")
            r(x+53,y+126,68,6,3,"#a4a8cc")
            r(x,y,174,113,11,"#292e51")
            r(x+6,y+6,162,100,6,back)
            c.save()
            c.beginPath();c.roundedRect(x+6,y+6,162,100,6,6);c.clip()
            c.fillStyle=shade
            c.beginPath()
            c.moveTo(x,y+100);c.bezierCurveTo(x+55,y+123,x+126,y+24,x+170,y+39)
            c.lineTo(x+180,y+120);c.lineTo(x,y+119);c.fill()
            c.restore()
        }
        r(4,194,473,6,3,"#b8badd")
        screen(18,62,"#a4b7f9","#6b84e8")
        screen(289,62,"#f3819a","#c1275d")
        r(38,81,116,72,5,"#f7f8ff")
        r(38,81,116,13,4,"#d4dcff")
        r(43,87,18,3,1,"#8493c5")
        r(38,93,26,60,2,"#e8ebfb")
        for (let i=0;i<3;i++) {
            r(71,101+16*i,13,10,2,"#efb857")
            r(90,103+16*i,49-i*6,5,2,"#b2b9d1")
        }
        r(296,68,160,9,3,"#373151")
        r(331,88,102,57,5,"#fffaff")
        r(331,88,102,10,3,"#ffd9e2")
        for(let i=0;i<3;i++) {
            r(340+30*i,106,23,20,4,["#fdaf6a","#7e91ec","#dd5080"][i])
            r(342+30*i,130,19,4,2,"#c6b7cd")
        }
        r(341,151,72,12,6,"#393251")
        for(let i=0;i<5;i++)r(347+i*13,153.5,7,7,2,["#eb718b","#eeb855","#83d8c8","#f4a8c0","#afbffa"][i])
        c.beginPath(); c.moveTo(107,54); c.bezierCurveTo(147,5,328,5,368,52)
        c.setLineDash([6,7]);c.strokeStyle="#a673aa";c.lineWidth=2.7;c.stroke();c.setLineDash([])
        line([354,51,369,53,369,39],"#b5376a",3)
        c.save();c.translate(202,48);c.rotate(-.16)
        r(0,0,38,21,6,"#e68d32");r(0,8,79,49,6,"#e68d32")
        r(7,11,65,41,3,"#ffffff");r(12,16,55,3,1,"#f0ccd1")
        r(0,23,80,40,6,"#ffca65")
        line([31,42,49,42],"#a94e37",3);line([42,35,49,42,42,49],"#a94e37",3)
        c.restore()
        for (let p of [[214,146],[263,136],[235,165]]) {
            line([p[0]-4,p[1],p[0]+4,p[1]],"#bd658b",2)
            line([p[0],p[1]-4,p[0],p[1]+4],"#bd658b",2)
        }
    }
}
