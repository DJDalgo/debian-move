import QtQuick

// Small vector symbols keep their stroke weight at fractional desktop scaling.
Canvas {
    id: icon
    property string name: ""
    property color ink: "#27304b"
    property real weight: 1.8
    implicitWidth: 22
    implicitHeight: implicitWidth
    onInkChanged: requestPaint()
    onNameChanged: requestPaint()
    onWeightChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onPaint: {
        const c = getContext("2d")
        c.reset()
        c.clearRect(0, 0, width, height)
        c.scale(width / 24, height / 24)
        c.strokeStyle = ink
        c.fillStyle = ink
        c.lineWidth = weight
        c.lineCap = "round"
        c.lineJoin = "round"
        function line(p, fill = false) {
            c.beginPath()
            c.moveTo(p[0], p[1])
            for (let i=2; i<p.length; i+=2) c.lineTo(p[i], p[i+1])
            if (fill) { c.closePath(); c.fill() } else c.stroke()
        }
        function box(x,y,w,h,r=2) {
            c.beginPath()
            c.roundedRect(x,y,w,h,r,r)
            c.stroke()
        }
        function circle(x,y,r,fill=false) {
            c.beginPath()
            c.arc(x,y,r,0,Math.PI*2)
            if (fill) c.fill(); else c.stroke()
        }
        switch (name) {
        case "brand":
            c.fillStyle = "#ffb9aa"
            line([1,4,9,4,15,12,9,20,1,20,7,12],true)
            c.fillStyle = "#fb5d8a"
            line([11,4,18,4,24,12,18,20,11,20,17,12],true)
            break
        case "dashboard":
            box(3,3,7,8,1.4); box(14,3,7,5,1.4); box(3,15,7,6,1.4); box(14,12,7,9,1.4)
            break
        case "apps":
            for (const x of [3,14]) for (const y of [3,14]) box(x,y,7,7,1.6)
            break
        case "folder":
            line([2.5,6,2.5,19,21.5,19,21.5,7.5,11,7.5,8,4.5,2.5,4.5,2.5,6])
            line([3,10.5,21,10.5]); break
        case "files":
            line([5,3,14,3,19,8,19,21,5,21,5,3]); line([14,3,14,8,19,8])
            line([9,12,15,12]); line([9,16,13,16]); break
        case "drive":
            box(2.5,12,19,8); line([2.5,14,5.5,4,18.5,4,21.5,14])
            circle(6,16,1,true); circle(9.5,16,1,true); break
        case "display":
            box(2,4,20,13); line([12,17,12,21]); line([8,21,16,21]); break
        case "start":
            line([3,11,12,3,21,11]); line([5,10,5,21,10,21,10,15,14,15,14,21,19,21,19,10]); break
        case "review":
            box(4,4,16,17); box(9,2,6,4,1.5); line([8,13,11,16,16,10]); break
        case "safe":
            line([12,2,20,5,20,11,19,15,16,19,12,22,8,19,5,15,4,11,4,5,12,2])
            line([8,11,11,14,16,9]); break
        case "arrow":
            line([4,12,20,12]); line([13,5,20,12,13,19]); break
        case "back":
            line([20,12,4,12]); line([11,5,4,12,11,19]); break
        case "sync":
            c.beginPath(); c.arc(12,12,8,3.35,5.9); c.stroke()
            line([15,9,20,9,20,4])
            c.beginPath(); c.arc(12,12,8,0.22,2.75); c.stroke()
            line([4,20,4,15,9,15]); break
        case "plus": line([5,12,19,12]); line([12,5,12,19]); break
        case "check": line([4,12,9,17,20,6]); break
        case "close": line([6,6,18,18]); line([18,6,6,18]); break
        case "done": circle(12,12,9.5); line([7.5,12,10.7,15.2,16.8,9]); break
        case "info": circle(12,12,9.5); circle(12,7.5,1.1,true); line([12,11,12,16]); break
        case "warning":
            line([12,3,22,21,2,21,12,3]); line([12,10,12,14]); circle(12,17.5,1,true); break
        case "search": circle(10,10,7); line([15.5,15.5,21,21]); break
        case "moon":
            c.beginPath(); c.moveTo(20.8,15.4)
            c.bezierCurveTo(13.7,17,7.8,10.3,10.7,3)
            c.bezierCurveTo(1.7,4.4,1.1,17,8.5,20)
            c.bezierCurveTo(14,22,19,19,20.8,15.4); c.stroke(); break
        case "sun":
            circle(12,12,4.5)
            for(let i=0;i<8;i++){
                const a=i*Math.PI/4
                line([12+7.5*Math.cos(a),12+7.5*Math.sin(a),12+10*Math.cos(a),12+10*Math.sin(a)])
            }
            break
        case "game":
            c.beginPath(); c.moveTo(7,6); c.lineTo(17,6)
            c.bezierCurveTo(23,6,24,25,18,18); c.lineTo(15,15); c.lineTo(9,15); c.lineTo(6,18)
            c.bezierCurveTo(0,25,1,6,7,6); c.stroke()
            line([6,11,10,11]); line([8,9,8,13]); circle(15,12,1,true); circle(17.5,10,1,true); break
        case "import":
            line([12,3,12,15]); line([7,10,12,15,17,10]); line([3,15,3,20,21,20,21,15]); break
        case "link":
            line([5,10,5,19,19,19,19,14]); line([11,13,20,4]); line([12,4,20,4,20,12]); break
        case "user":
            circle(12,7.5,4); c.beginPath(); c.arc(12,21,7.5,Math.PI,Math.PI*2); c.stroke(); break
        case "time": circle(12,12,9); line([12,6,12,12,16,14]); break
        }
    }
}
