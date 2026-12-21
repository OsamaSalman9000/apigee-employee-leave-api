// ES5 for the Apigee JavaScript runtime. Never echo user input in errors.
(function () {
    function fail(message) {
        context.setVariable("leave.validationError", message);
    }
    function validDate(s) {
        if (typeof s !== "string" || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(s)) return false;
        var y = +s.slice(0,4), m = +s.slice(5,7), d = +s.slice(8);
        var leap = y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0);
        var days = [0,31,leap ? 29 : 28,31,30,31,30,31,31,30,31,30,31];
        return y > 0 && m >= 1 && m <= 12 && d >= 1 && d <= days[m];
    }
    var type = String(context.getVariable("request.header.Content-Type") || "");
    if (!/^\s*application\/json\s*(;|$)/i.test(type)) return fail("Expected application/json.");
    var body;
    try { body = JSON.parse(String(context.getVariable("request.content"))); }
    catch (e) { return fail("Malformed JSON."); }
    if (!body || typeof body !== "object" || Array.isArray(body)) return fail("Expected a JSON object.");
    var fields = ["employeeId","leaveType","startDate","endDate","reason"];
    var keys = Object.keys(body);
    for (var i = 0; i < keys.length; i++) {
        if (fields.indexOf(keys[i]) === -1) return fail("Unexpected field in request.");
    }
    if (typeof body.employeeId !== "string" || !/^EMP-[0-9]{4}$/.test(body.employeeId))
        return fail("employeeId must match EMP-0000.");
    if (["ANNUAL","SICK","UNPAID"].indexOf(body.leaveType) < 0)
        return fail("leaveType must be ANNUAL, SICK or UNPAID.");
    if (!validDate(body.startDate) || !validDate(body.endDate))
        return fail("Provide valid startDate and endDate in YYYY-MM-DD format.");
    if (body.endDate < body.startDate) return fail("endDate cannot be before startDate.");
    if (body.reason !== undefined && (typeof body.reason !== "string" ||
        body.reason.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g, "x").length > 250))
        return fail("reason must be a string of at most 250 characters.");
    body.status = "PENDING";
    body.createdAt = new Date().toISOString();
    context.setVariable("request.content", JSON.stringify(body));
}());
